"""Vision-based OCR engine using Ollama GLM-4V or similar multimodal models."""

import logging

from app.ai.pipeline import get_llm_provider
from app.ocr.engine import OCREngine

logger = logging.getLogger(__name__)


class VisionOCREngine(OCREngine):
    """Vision model-based OCR for layout-aware document understanding."""

    async def extract_text(self, file_path: str) -> str:
        """Extract text using a vision model."""
        provider = get_llm_provider()
        prompt = (
            "Extract ALL text from this document image. "
            "Preserve the original structure including headings, paragraphs, lists, and tables. "
            "Output the text exactly as it appears, maintaining the reading order."
        )
        try:
            return await provider.generate_with_image(prompt=prompt, image_path=file_path)
        except Exception as e:
            logger.error(f"Vision OCR error: {e}")
            raise

    async def extract_structured(self, file_path: str) -> dict:
        """Extract structured content from document image."""
        provider = get_llm_provider()
        prompt = (
            "Analyze this document image and extract its content in a structured format. "
            "Identify and separate: headings, paragraphs, tables, figures, equations, and references. "
            "Return a JSON object with keys: 'headings', 'paragraphs', 'tables', 'equations', 'references'. "
            "For tables, provide the data in a structured format with rows and columns."
        )
        try:
            response = await provider.generate_with_image(prompt=prompt, image_path=file_path)
            import json
            try:
                return json.loads(response)
            except json.JSONDecodeError:
                return {"text": response, "blocks": [], "confidence": 0.0}
        except Exception as e:
            logger.error(f"Vision structured OCR error: {e}")
            return {"text": "", "blocks": [], "confidence": 0.0, "error": str(e)}
