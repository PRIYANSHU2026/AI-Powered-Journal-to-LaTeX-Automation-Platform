"""Document schemas."""

from datetime import datetime

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    """Uploaded document response."""
    id: str
    project_id: str
    filename: str
    original_filename: str
    file_path: str
    file_type: str
    file_size: int
    is_scanned: bool | None
    content_text: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class OcrResultResponse(BaseModel):
    """OCR result response."""
    id: str
    document_id: str
    engine: str
    raw_text: str | None
    structured_json: dict | None
    confidence: float | None
    language: str | None

    model_config = {"from_attributes": True}
