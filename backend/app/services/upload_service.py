"""Upload service for file processing and storage."""

import os
import uuid
import shutil
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import settings
from app.core.exceptions import BadRequestError
from app.models.document import Document
from app.models.image import Image
from app.services.document_parser import document_parser
from app.services.section_classifier import classify_sections
from app.repositories.project_repo import project_repo

# Allowed file types and their categories
DOCUMENT_TYPES = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "docx",
    ".md": "markdown",
    ".txt": "txt",
    ".tex": "tex",
}

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
}

TEMPLATE_TYPES = {
    ".tex": "tex",
    ".cls": "cls",
    ".sty": "sty",
    ".bst": "bst",
    ".zip": "zip",
}

ALLOWED_EXTENSIONS = set(DOCUMENT_TYPES.keys()) | set(IMAGE_TYPES.keys()) | set(TEMPLATE_TYPES.keys())


class UploadService:
    """Handles file uploads, validation, and storage."""

    def __init__(self):
        settings.ensure_directories()

    def _validate_file(self, file: UploadFile) -> str:
        """Validate file type and size. Returns the file extension."""
        if not file.filename:
            raise BadRequestError("Filename is required")

        ext = Path(file.filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise BadRequestError(
                f"File type '{ext}' not supported. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            )
        return ext

    def _generate_storage_path(self, project_id: str, filename: str, category: str) -> str:
        """Generate a unique storage path for the file."""
        unique_name = f"{uuid.uuid4().hex}_{filename}"
        return os.path.join(settings.UPLOAD_PATH, project_id, category, unique_name)

    async def upload_document(
        self, db: AsyncSession, project_id: str, file: UploadFile
    ) -> Document:
        """Upload and store a document file."""
        ext = self._validate_file(file)

        if ext not in DOCUMENT_TYPES:
            raise BadRequestError(f"'{ext}' is not a valid document type")

        storage_path = self._generate_storage_path(project_id, file.filename, "documents")
        os.makedirs(os.path.dirname(storage_path), exist_ok=True)

        # Save file to disk
        file_size = 0
        with open(storage_path, "wb") as f:
            content = await file.read()
            f.write(content)
            file_size = len(content)

        # Determine if likely scanned (PDFs might be scanned)
        is_scanned = False
        content_text = ""
        structured_data = None
        
        if ext == ".pdf":
            try:
                structured_data = document_parser.parse_pdf(storage_path)
                content_text = structured_data["raw_text"]
                if len(content_text.strip()) < 100:
                    is_scanned = True
            except Exception as e:
                import logging
                logging.error(f"PDF extraction failed: {e}")
                is_scanned, content_text = await self._check_if_scanned_pdf(storage_path)
        elif ext in [".txt", ".md", ".tex"]:
            try:
                with open(storage_path, "r", encoding="utf-8", errors="ignore") as f:
                    content_text = f.read()
            except Exception as e:
                import logging
                logging.error(f"Text extraction failed: {e}")
        elif ext in [".docx", ".doc"]:
            try:
                import docx
                doc_file = docx.Document(storage_path)
                content_text = "\n".join([p.text for p in doc_file.paragraphs])
            except Exception as e:
                import logging
                logging.error(f"Docx extraction failed: {e}")

        # Update the project's metadata with extracted structural components (Phase 1)
        if structured_data and not is_scanned:
            project = await project_repo.get_by_id(db, project_id)
            if project:
                current_metadata = project.metadata_json or {}
                
                # Save extracted images to DB and disk
                extracted_figures = structured_data.get("figures", [])
                for fig in extracted_figures:
                    if "bytes" in fig:
                        img_bytes = fig.pop("bytes")
                        img_ext = fig.get("ext", "png")
                        img_filename = f"{fig['id']}.{img_ext}"
                        
                        img_storage_path = self._generate_storage_path(project_id, img_filename, "images")
                        os.makedirs(os.path.dirname(img_storage_path), exist_ok=True)
                        
                        with open(img_storage_path, "wb") as f:
                            f.write(img_bytes)
                            
                        # Create Image record
                        img_record = Image(
                            project_id=project_id,
                            filename=os.path.basename(img_storage_path),
                            original_filename=img_filename,
                            file_path=img_storage_path,
                            file_size=len(img_bytes),
                            mime_type=f"image/{img_ext}",
                        )
                        db.add(img_record)
                        # We'll keep the storage_path in the JSON for the frontend
                        fig["storage_path"] = img_storage_path
                
                # Append tables, figures, equations
                current_metadata["tables"] = current_metadata.get("tables", []) + structured_data["tables"]
                current_metadata["figures"] = current_metadata.get("figures", []) + extracted_figures
                current_metadata["equations"] = current_metadata.get("equations", []) + structured_data["equations"]
                project.metadata_json = current_metadata
                
                # Immediately classify sections based on the raw text and update sections_json
                classified_sections = classify_sections(content_text)
                
                # Also embed tables/figures into the section classifier output to make them accessible
                classified_sections["tables"] = current_metadata["tables"]
                classified_sections["figures"] = current_metadata["figures"]
                classified_sections["equations"] = current_metadata["equations"]
                
                project.sections_json = classified_sections
                await db.flush()

        doc = Document(
            project_id=project_id,
            filename=os.path.basename(storage_path),
            original_filename=file.filename,
            file_type=DOCUMENT_TYPES[ext],
            file_path=storage_path,
            file_size=file_size,
            is_scanned=is_scanned,
            mime_type=file.content_type,
            content_text=content_text if not is_scanned else "",
        )
        db.add(doc)
        await db.flush()
        await db.refresh(doc)
        return doc

    async def upload_image(
        self, db: AsyncSession, project_id: str, file: UploadFile
    ) -> Image:
        """Upload and store an image file."""
        ext = self._validate_file(file)

        if ext not in IMAGE_TYPES:
            raise BadRequestError(f"'{ext}' is not a valid image type")

        storage_path = self._generate_storage_path(project_id, file.filename, "images")
        os.makedirs(os.path.dirname(storage_path), exist_ok=True)

        file_size = 0
        with open(storage_path, "wb") as f:
            content = await file.read()
            f.write(content)
            file_size = len(content)

        img = Image(
            project_id=project_id,
            filename=os.path.basename(storage_path),
            original_filename=file.filename,
            file_path=storage_path,
            file_size=file_size,
            mime_type=IMAGE_TYPES[ext],
        )
        db.add(img)
        await db.flush()
        await db.refresh(img)
        return img

    async def upload_files(
        self, db: AsyncSession, project_id: str, files: list[UploadFile]
    ) -> dict:
        """Upload multiple files, categorizing them automatically."""
        documents = []
        images = []
        errors = []

        for file in files:
            try:
                ext = Path(file.filename).suffix.lower()
                if ext in DOCUMENT_TYPES:
                    doc = await self.upload_document(db, project_id, file)
                    documents.append(doc)
                elif ext in IMAGE_TYPES:
                    img = await self.upload_image(db, project_id, file)
                    images.append(img)
                else:
                    errors.append(f"Unsupported file type: {file.filename}")
            except Exception as e:
                errors.append(f"Error uploading {file.filename}: {str(e)}")

        return {
            "documents": documents,
            "images": images,
            "errors": errors,
        }

    async def _check_if_scanned_pdf(self, pdf_path: str) -> tuple[bool, str]:
        """Check if a PDF is scanned (image-only) by attempting text extraction."""
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(pdf_path)
            total_text = ""
            for page in doc:
                total_text += page.get_text()
            doc.close()

            # If very little text found relative to page count, likely scanned
            if len(total_text.strip()) < 100:
                return True, total_text
            return False, total_text
        except Exception:
            return False, ""


upload_service = UploadService()
