"""Document repository for file management."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.ocr_result import OcrResult
from app.repositories.base import BaseRepository


class DocumentRepository(BaseRepository[Document]):
    def __init__(self):
        super().__init__(Document)

    async def get_project_documents(
        self, db: AsyncSession, project_id: str
    ) -> list[Document]:
        """Get all documents for a project."""
        result = await db.execute(
            select(Document).where(Document.project_id == project_id)
        )
        return list(result.scalars().all())

    async def create_ocr_result(
        self,
        db: AsyncSession,
        document_id: str,
        engine: str,
        raw_text: str | None = None,
        structured_json: dict | None = None,
        confidence: float | None = None,
        language: str = "en",
    ) -> OcrResult:
        """Store OCR results for a document."""
        ocr = OcrResult(
            document_id=document_id,
            engine=engine,
            raw_text=raw_text,
            structured_json=structured_json,
            confidence=confidence,
            language=language,
        )
        db.add(ocr)
        await db.flush()
        await db.refresh(ocr)
        return ocr


document_repo = DocumentRepository()
