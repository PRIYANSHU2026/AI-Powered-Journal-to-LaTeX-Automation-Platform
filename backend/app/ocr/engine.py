"""Abstract OCR engine interface."""

from abc import ABC, abstractmethod


class OCREngine(ABC):
    """Abstract base class for OCR engines."""

    @abstractmethod
    async def extract_text(self, file_path: str) -> str:
        """Extract text from an image or scanned PDF."""
        pass

    @abstractmethod
    async def extract_structured(self, file_path: str) -> dict:
        """Extract structured data (text, tables, equations) from a document."""
        pass
