"""OcrResult model for storing OCR extraction results."""

import uuid

from sqlalchemy import String, Text, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class OcrResult(Base, TimestampMixin):
    __tablename__ = "ocr_results"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id"), nullable=False
    )
    engine: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # tesseract, easyocr, vision
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    language: Mapped[str | None] = mapped_column(String(20), default="en")
    page_count: Mapped[int | None] = mapped_column(nullable=True)

    # Relationships
    document = relationship("Document", back_populates="ocr_results")
