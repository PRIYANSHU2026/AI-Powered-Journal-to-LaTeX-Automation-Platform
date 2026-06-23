"""EasyOCR engine implementation."""

import logging
import os

from app.ocr.engine import OCREngine

logger = logging.getLogger(__name__)


class EasyOCREngine(OCREngine):
    """EasyOCR-based engine for complex/noisy documents."""

    def __init__(self, languages: list[str] | None = None):
        self.languages = languages or ["en"]
        self._reader = None

    def _get_reader(self):
        """Lazy-load the EasyOCR reader."""
        if self._reader is None:
            import easyocr
            self._reader = easyocr.Reader(self.languages, gpu=False)
        return self._reader

    async def extract_text(self, file_path: str) -> str:
        """Extract text using EasyOCR."""
        try:
            ext = os.path.splitext(file_path)[1].lower()

            if ext in [".png", ".jpg", ".jpeg", ".tiff", ".bmp"]:
                reader = self._get_reader()
                results = reader.readtext(file_path)
                text = " ".join([r[1] for r in results])
                return text

            elif ext == ".pdf":
                return await self._extract_from_pdf(file_path)

            else:
                raise ValueError(f"Unsupported file type: {ext}")

        except ImportError:
            logger.error("easyocr not installed")
            raise RuntimeError("EasyOCR is not available. Install easyocr.")
        except Exception as e:
            logger.error(f"EasyOCR error: {e}")
            raise

    async def extract_structured(self, file_path: str) -> dict:
        """Extract structured data with bounding boxes and confidence."""
        try:
            reader = self._get_reader()
            results = reader.readtext(file_path)

            blocks = []
            confidences = []
            full_text = []

            for bbox, text, confidence in results:
                full_text.append(text)
                confidences.append(confidence)
                blocks.append({
                    "text": text,
                    "confidence": confidence,
                    "bbox": bbox,
                })

            avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

            return {
                "text": " ".join(full_text),
                "blocks": blocks,
                "confidence": avg_confidence,
            }

        except Exception as e:
            logger.error(f"EasyOCR structured extraction error: {e}")
            return {"text": "", "blocks": [], "confidence": 0.0, "error": str(e)}

    async def _extract_from_pdf(self, pdf_path: str) -> str:
        """Extract text from scanned PDF pages using EasyOCR."""
        try:
            import fitz
            from PIL import Image
            import io

            doc = fitz.open(pdf_path)
            reader = self._get_reader()
            full_text = []

            for page_num in range(len(doc)):
                page = doc[page_num]
                pix = page.get_pixmap(dpi=300)
                img_data = pix.tobytes("png")

                # Save temp image for EasyOCR
                import tempfile
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    tmp.write(img_data)
                    tmp_path = tmp.name

                results = reader.readtext(tmp_path)
                page_text = " ".join([r[1] for r in results])
                full_text.append(page_text)
                os.unlink(tmp_path)

            doc.close()
            return "\n\n".join(full_text)

        except Exception as e:
            logger.error(f"EasyOCR PDF extraction error: {e}")
            raise
