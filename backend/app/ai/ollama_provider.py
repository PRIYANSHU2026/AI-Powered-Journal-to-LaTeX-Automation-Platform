"""Ollama LLM provider for local model inference."""

import base64
import logging

import httpx

from app.ai.provider import LLMProvider
from app.core import settings

logger = logging.getLogger(__name__)


def _is_stuck_repeating(text: str, min_period: int = 24, max_period: int = 2000) -> bool:
    """Detect whether the tail of `text` is a block of `min_period`..`max_period`
    characters immediately repeating against itself.

    A fixed-size "compare the last N chars to the N before that" check only
    catches repeats whose period happens to divide N evenly — a model
    looping on a 67-char sentence won't trip a check comparing two 200-char
    halves, since 200 isn't a multiple of 67. Scanning candidate period
    lengths catches a repeat regardless of how long the repeated unit is.
    `min_period` is set high enough to not flag legitimate short repeats
    (numbered list markers, table rules). `max_period` is large enough to
    catch a whole duplicated JSON edit-patch object (a real observed
    failure — a model re-emitting the same ~500-900 char patch twice in one
    response), not just short repeated phrases.
    """
    n = len(text)
    upper = min(max_period, n // 2)
    if upper < min_period:
        return False
    for period in range(upper, min_period - 1, -1):
        if text[n - period:] == text[n - 2 * period:n - period]:
            return True
    return False


def _request_timeout(max_tokens: int) -> float:
    """HTTP timeout scaled to how many tokens we actually asked for.

    A flat 120s was fine when every call asked for a few hundred tokens,
    but a reasoning model (deepseek-r1 and similar) asked for 8000 is
    generating for minutes on typical local hardware -- at a realistic
    15-30 tok/s that is 260-530s, so the request was being killed
    mid-generation every time. Directly observed: a real run where
    sections 3, 5 and 7 each showed exactly 60 two-second progress ticks
    (= 120s) and then silently fell back to raw unformatted text, while
    the shorter sections 4 and 6 finished normally. The per-section
    fallback made it look like nothing was wrong -- the log just never
    printed a checkmark for those sections.

    Budgets 10s per 100 requested tokens (a deliberately pessimistic
    ~10 tok/s), floored at the previous 120s so nothing gets FASTER than
    it used to be, and capped at 15 minutes so a genuinely stuck model
    still gives up rather than hanging the whole generation forever.
    """
    return max(120.0, min(900.0, max_tokens * 0.1))


class OllamaProvider(LLMProvider):
    """Ollama-based LLM provider for local model inference."""

    def __init__(self):
        self.base_url = settings.OLLAMA_BASE_URL
        self.model = settings.OLLAMA_MODEL
        self.vision_model = settings.OLLAMA_VISION_MODEL
        self._model_auto_detected = False

    async def _ensure_model(self):
        if self._model_auto_detected:
            return
        
        models = await self.list_models()
        if models:
            if self.model not in models:
                # Try to find a non-vision model (like llama)
                text_models = [m for m in models if not any(v in m.lower() for v in ["llava", "bakllava", "moondream", "glm", "vision", "minicpm-v"])]
                fallback = text_models[0] if text_models else models[0]
                logger.info(f"Ollama model '{self.model}' not found locally. Falling back to '{fallback}'")
                self.model = fallback
        self._model_auto_detected = True

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        model_name: str | None = None,
        num_ctx: int = 8192,
    ) -> str:
        """Generate text using Ollama."""
        await self._ensure_model()
        target_model = model_name if model_name else self.model
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            async with httpx.AsyncClient(timeout=_request_timeout(max_tokens)) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": target_model,
                        "messages": messages,
                        "stream": False,
                        "options": {
                            "temperature": temperature,
                            "num_predict": max_tokens,
                            "num_ctx": num_ctx,
                            # Local/quantized models are prone to degenerating into
                            # repeating the same phrase once they lose the thread —
                            # this discourages the sampler from re-picking recently
                            # used tokens.
                            "repeat_penalty": 1.15,
                            "repeat_last_n": 256,
                        },
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data.get("message", {}).get("content", "")
        except httpx.HTTPError as e:
            logger.error(f"Ollama API error: {e}")
            raise RuntimeError(f"Ollama API error: {e}")

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        model_name: str | None = None,
        num_ctx: int = 8192,
    ):
        """Generate text completion as an async stream using Ollama."""
        import json
        await self._ensure_model()
        target_model = model_name if model_name else self.model
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        # Repetition circuit breaker: once a local model starts looping it
        # tends to cycle the same block of text verbatim rather than drifting,
        # so a repeated window is a reliable "stuck" signal. Without this the
        # request just runs silently to max_tokens with the UI looking hung.
        generated = ""
        last_check_len = 0

        try:
            async with httpx.AsyncClient(timeout=_request_timeout(max_tokens)) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/api/chat",
                    json={
                        "model": target_model,
                        "messages": messages,
                        "stream": True,
                        "options": {
                            "temperature": temperature,
                            "num_predict": max_tokens,
                            "num_ctx": num_ctx,
                            "repeat_penalty": 1.15,
                            "repeat_last_n": 256,
                        },
                    },
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                            content = data.get("message", {}).get("content", "")
                        except json.JSONDecodeError:
                            continue
                        if not content:
                            continue
                        generated += content
                        yield content
                        if len(generated) - last_check_len >= 50 and len(generated) >= 200:
                            last_check_len = len(generated)
                            if _is_stuck_repeating(generated):
                                logger.warning("Ollama stream repetition loop detected — aborting stream early")
                                yield (
                                    "\n\n❌ Stopped: the model got stuck repeating "
                                    "itself. Try a shorter, more specific request, "
                                    "or select the exact text you want changed."
                                )
                                return
        except httpx.HTTPError as e:
            logger.error(f"Ollama streaming API error: {e}")
            raise RuntimeError(f"Ollama streaming API error: {e}")

    async def generate_with_image(
        self,
        prompt: str,
        image_path: str,
        system_prompt: str | None = None,
    ) -> str:
        """Generate completion with image using Ollama vision model."""
        # Read and encode image
        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode("utf-8")

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({
            "role": "user",
            "content": prompt,
            "images": [image_data],
        })

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.vision_model,
                        "messages": messages,
                        "stream": False,
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data.get("message", {}).get("content", "")
        except httpx.HTTPError as e:
            logger.error(f"Ollama Vision API error: {e}")
            raise RuntimeError(f"Ollama Vision API error: {e}")

    async def is_available(self) -> bool:
        """Check if Ollama is running and accessible."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                return response.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """List available models in Ollama."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                data = response.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []
