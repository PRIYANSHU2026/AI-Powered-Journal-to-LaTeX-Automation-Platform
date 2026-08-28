"""Model Capability Router - Detects and profiles LLM capabilities."""

import json
import logging
import re
from enum import Enum
from pathlib import Path
from typing import Optional
from pydantic import BaseModel

logger = logging.getLogger(__name__)


def _parse_param_size_b(model_name_lower: str) -> Optional[float]:
    """Parse the parameter count in billions from an Ollama-style model tag
    (e.g. "qwen2.5:14b", "llama3.1:8b", "deepseek-r1:32b"). Returns None if
    no size could be determined from the name.
    """
    m = re.search(r'(\d+(?:\.\d+)?)\s*b\b', model_name_lower)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def _parse_param_size_hint(hint: str) -> Optional[float]:
    """Parse a parameter count in billions from Ollama's own
    `details.parameter_size` metadata (e.g. "14.8B", "7B"). This is the
    ground truth reported by Ollama itself, so it's preferred over
    regex-guessing from the tag name — a model pulled without an explicit
    size suffix in its tag (e.g. "qwen2.5:latest") would otherwise parse as
    size-unknown from the name alone even though it may be 7B+.
    """
    if not hint:
        return None
    m = re.search(r'(\d+(?:\.\d+)?)', hint)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


class PipelineMode(str, Enum):
    LIGHTWEIGHT = "LIGHTWEIGHT"
    REASONING = "REASONING"


class ModelCapabilityProfile(BaseModel):
    model_name: str
    parameter_size: str = "unknown"
    reasoning_capable: bool = False
    vision_capable: bool = False
    long_context: bool = False
    code_capable: bool = False
    structured_output: bool = True
    recommended_pipeline: PipelineMode = PipelineMode.LIGHTWEIGHT

    model_config = {"protected_namespaces": ()}


class ModelCapabilityRouter:
    """Detects capabilities of LLMs and routes them to the appropriate pipeline."""

    def __init__(self):
        # We can define a hardcoded override or registry here.
        self._manual_overrides: dict[str, ModelCapabilityProfile] = {
            "llama3.2:1b": ModelCapabilityProfile(
                model_name="llama3.2:1b",
                parameter_size="1b",
                reasoning_capable=False,
                recommended_pipeline=PipelineMode.LIGHTWEIGHT,
            ),
            "llama3.2:3b": ModelCapabilityProfile(
                model_name="llama3.2:3b",
                parameter_size="3b",
                reasoning_capable=False,
                recommended_pipeline=PipelineMode.LIGHTWEIGHT,
            ),
            # deepseek-r1 (any size) is handled by the dynamic detection below
            # via _REASONING_FAMILY_TERMS — that also correctly parses its
            # actual parameter size (e.g. "7b", "32b") instead of "unknown".
        }

    # Model families capable of reliably planning/verifying a full paper
    # transformation once they're large enough — as opposed to models that
    # are architected for chain-of-thought reasoning at any size (handled
    # separately below via _REASONING_FAMILY_TERMS).
    _CAPABLE_FAMILY_TERMS = (
        "qwen", "llama3", "llama-3", "mistral", "mixtral", "gemma2", "gemma3",
        "phi3", "phi4", "command-r", "yi",
    )
    # Explicitly reasoning-mode models/families — these qualify for the
    # REASONING pipeline regardless of parameter count, since they're built
    # for chain-of-thought rather than just being "a big instruct model".
    _REASONING_FAMILY_TERMS = ("r1", "reasoning", "qwq", "qvq", "o1", "deepseek")
    # Minimum parameter size (in billions) for a general-purpose "capable
    # family" model to be trusted with the REASONING pipeline — below this,
    # even a Qwen/Llama-family model is routed to the safe deterministic path.
    MIN_REASONING_PARAMS_B = 5.0

    def detect_profile(
        self, model_name: str, parameter_size_hint: Optional[str] = None
    ) -> ModelCapabilityProfile:
        """Dynamically build a capability profile for the given model name.

        `parameter_size_hint` is Ollama's own `details.parameter_size`
        field (e.g. "14.8B"), when available from `/api/tags` — it's
        preferred over the tag-name regex since it's authoritative and
        catches models pulled without an explicit size suffix in their tag.
        """
        model_name_lower = model_name.lower()

        # Check manual overrides first
        for key, profile in self._manual_overrides.items():
            if key in model_name_lower:
                return profile

        # Dynamic detection
        profile = ModelCapabilityProfile(model_name=model_name)

        param_size_b = _parse_param_size_hint(parameter_size_hint) if parameter_size_hint else None
        if param_size_b is None:
            param_size_b = _parse_param_size_b(model_name_lower)
        if param_size_b is not None:
            profile.parameter_size = f"{param_size_b:g}b"

        is_reasoning_family = any(term in model_name_lower for term in self._REASONING_FAMILY_TERMS)
        is_capable_family = any(term in model_name_lower for term in self._CAPABLE_FAMILY_TERMS)
        is_large_enough = param_size_b is not None and param_size_b >= self.MIN_REASONING_PARAMS_B

        # Reasoning-architected models qualify at any size; a general-purpose
        # capable family (Qwen, Llama 3, Mistral, ...) only qualifies once
        # it's actually large enough to plan/verify reliably — a 1-3B model
        # from the same family stays on the lightweight deterministic path.
        if is_reasoning_family or (is_capable_family and is_large_enough):
            profile.reasoning_capable = True
            profile.long_context = True
            profile.recommended_pipeline = PipelineMode.REASONING

        # Detect vision
        if any(term in model_name_lower for term in ["vision", "llava", "pixtral"]):
            profile.vision_capable = True

        # Detect size for context limits (named large tiers, or any parsed
        # size at or above 30B regardless of family)
        if any(term in model_name_lower for term in ["70b", "32b", "72b"]) or (param_size_b is not None and param_size_b >= 30):
            profile.long_context = True

        return profile

    def get_pipeline_mode(self, model_name: str | None) -> PipelineMode:
        """Return the pipeline mode for the provided model."""
        if not model_name:
            # Default fallback
            return PipelineMode.LIGHTWEIGHT
        
        profile = self.detect_profile(model_name)
        return profile.recommended_pipeline


# Singleton router instance
model_router = ModelCapabilityRouter()
