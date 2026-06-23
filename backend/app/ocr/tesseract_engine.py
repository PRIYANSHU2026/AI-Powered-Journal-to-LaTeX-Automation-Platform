"""Tesseract OCR engine implementation."""

import logging
import os
import tempfile

from app.ocr.engine import OCREngine

logger = logging.getLogger(__name__)


class TesseractEngine(OCREngine):
    """Tesseract-based OCR engine for clean, printed documents."""

    async def extract_text(self, file_path: str) -> str:
        """Extract text from image/PDF using Tesseract."""
        try:
            import pytesseract
            from PIL import Image

            ext = os.path.splitext(file_path)[1].lower()

            if ext in [".png", ".jpg", ".jpeg", ".tiff", ".bmp"]:
                image = Image.open(file_path)
                text = pytesseract.image_to_string(image)
                return text

            elif ext == ".pdf":
                return await self._extract_from_pdf(file_path)

            else:
                raise ValueError(f"Unsupported file type for OCR: {ext}")

        except ImportError:
            logger.error("pytesseract not installed")
            raise RuntimeError("Tesseract OCR is not available. Install pytesseract.")
        except Exception as e:
            logger.error(f"Tesseract OCR error: {e}")
            raise

    async def extract_structured(self, file_path: str) -> dict:
        """Extract structured data with bounding boxes."""
        try:
            import pytesseract
            from PIL import Image

            ext = os.path.splitext(file_path)[1].lower()
            result = {"text": "", "blocks": [], "confidence": 0.0}

            if ext in [".png", ".jpg", ".jpeg", ".tiff", ".bmp"]:
                image = Image.open(file_path)
                data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)

                result["text"] = pytesseract.image_to_string(image)

                # Calculate average confidence
                confidences = [c for c in data["conf"] if c > 0]
                result["confidence"] = sum(confidences) / len(confidences) if confidences else 0.0

                # Group by blocks
                current_block = {"text": "", "lines": []}
                for i, text in enumerate(data["text"]):
                    if text.strip():
                        current_block["text"] += text + " "
                        current_block["lines"].append({
                            "text": text,
                            "x": data["left"][i],
                            "y": data["top"][i],
                            "w": data["width"][i],
                            "h": data["height"][i],
                            "conf": data["conf"][i],
                        })
                if current_block["text"]:
                    result["blocks"].append(current_block)

            elif ext == ".pdf":
                result["text"] = await self._extract_from_pdf(file_path)

            return result

        except Exception as e:
            logger.error(f"Tesseract structured extraction error: {e}")
            return {"text": "", "blocks": [], "confidence": 0.0, "error": str(e)}

    async def _extract_from_pdf(self, pdf_path: str) -> str:
        """Extract text from a scanned PDF using Tesseract."""
        try:
            import fitz  # PyMuPDF
            import pytesseract
            from PIL import Image
            import io

            doc = fitz.open(pdf_path)
            full_text = []

            for page_num in range(len(doc)):
                page = doc[page_num]
                # Render page to image
                pix = page.get_pixmap(dpi=300)
                img_data = pix.tobytes("png")
                image = Image.open(io.BytesIO(img_data))
                text = pytesseract.image_to_string(image)
                full_text.append(text)

            doc.close()
            return "\n\n".join(full_text)

        except Exception as e:
            logger.error(f"PDF OCR error: {e}")
            raise
