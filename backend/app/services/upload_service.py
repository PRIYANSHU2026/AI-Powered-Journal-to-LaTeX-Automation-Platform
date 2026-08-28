"""Upload service for file processing and storage.

Integrates the multimodal Document IR pipeline:
  PDF  → document_parser.parse_pdf_to_ir()
  DOCX → docx_parser.parse()
  
Runs a completeness audit after extraction and stores the IR in project metadata.
"""

import io
import os
import re
import uuid
import logging
from typing import BinaryIO
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core import settings
from app.core.exceptions import BadRequestError
from app.models.document import Document
from app.models.image import Image
from app.services.document_parser import document_parser
from app.services.docx_parser import docx_parser
from app.services.section_classifier import classify_sections
from app.services import heading_hierarchy
from app.repositories.project_repo import project_repo

logger = logging.getLogger(__name__)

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

    async def _apply_document_ir(
        self, db: AsyncSession, project_id: str, document_ir, source_label: str = "", replace: bool = False,
    ) -> None:
        """Save extracted images and update project metadata/sections from a parsed DocumentIR.

        With replace=True (used by reextract_document), previously-extracted
        images/tables/figures/equations for this project are discarded first
        instead of appended to — otherwise re-extracting the same document
        would duplicate everything on top of the stale data instead of
        replacing it.
        """
        project = await project_repo.get_by_id(db, project_id)
        if not project:
            return

        current_metadata = project.metadata_json or {}

        if replace:
            result = await db.execute(select(Image).where(Image.project_id == project_id))
            for old_img in result.scalars().all():
                if old_img.file_path and os.path.exists(old_img.file_path):
                    try:
                        os.remove(old_img.file_path)
                    except OSError:
                        pass
                await db.delete(old_img)
            current_metadata = {k: v for k, v in current_metadata.items() if k not in ("tables", "figures", "equations", "elements")}

        # Save extracted images to DB and disk
        extracted_figures = []
        for fig in document_ir.figures:
            if fig.image_bytes:
                img_ext = fig.image_ext or "png"
                img_filename = f"{fig.id}.{img_ext}"

                img_storage_path = self._generate_storage_path(project_id, img_filename, "images")
                os.makedirs(os.path.dirname(img_storage_path), exist_ok=True)

                with open(img_storage_path, "wb") as f:
                    f.write(fig.image_bytes)

                # Create Image record in DB
                img_record = Image(
                    project_id=project_id,
                    filename=os.path.basename(img_storage_path),
                    original_filename=img_filename,
                    file_path=img_storage_path,
                    file_size=len(fig.image_bytes),
                    mime_type=f"image/{img_ext}",
                )
                db.add(img_record)

                # Update figure's asset path
                fig.asset_path = img_storage_path

                extracted_figures.append({
                    "id": fig.id,
                    "page": fig.page,
                    "bbox": [fig.bbox.x0, fig.bbox.y0, fig.bbox.x1, fig.bbox.y1] if fig.bbox else [0, 0, 0, 0],
                    "width": fig.image_width,
                    "height": fig.image_height,
                    "ext": img_ext,
                    "caption": fig.caption,
                    "storage_path": img_storage_path,
                })

        # Build tables metadata
        tables_meta = []
        for tbl in document_ir.tables:
            tables_meta.append({
                "id": tbl.id,
                "caption": tbl.caption,
                "headers": tbl.headers,
                "rows": tbl.rows,
                "page": tbl.page,
                "bbox": [tbl.bbox.x0, tbl.bbox.y0, tbl.bbox.x1, tbl.bbox.y1] if tbl.bbox else [0, 0, 0, 0],
            })

        # Build equations metadata
        equations_meta = []
        for eq in document_ir.equations:
            equations_meta.append({
                "id": eq.id,
                "latex": eq.latex,
                "page": eq.page,
                "bbox": [eq.bbox.x0, eq.bbox.y0, eq.bbox.x1, eq.bbox.y1] if eq.bbox else [0, 0, 0, 0],
            })

        # Update project metadata with all extracted components
        current_metadata["tables"] = current_metadata.get("tables", []) + tables_meta
        current_metadata["figures"] = current_metadata.get("figures", []) + extracted_figures
        current_metadata["equations"] = current_metadata.get("equations", []) + equations_meta
        current_metadata["audit"] = document_ir.audit.model_dump()

        # We must save legacy_elements (with page mappings) so AI classification can rebuild page_range
        legacy_elements = []
        for el in document_ir.get_all_elements_sorted():
            legacy_elements.append({
                "type": el.type.upper(),
                "page": el.page,
                "text": getattr(el, 'content', getattr(el, 'heading', getattr(el, 'raw_text', ''))),
            })
        current_metadata["elements"] = current_metadata.get("elements", []) + legacy_elements

        project.metadata_json = current_metadata

        # Convert IR to classified sections for template_filler compatibility
        classified = document_ir.to_classified_dict()
        classified["tables"] = current_metadata["tables"]
        classified["figures"] = current_metadata["figures"]
        classified["equations"] = current_metadata["equations"]

        project.sections_json = classified

        flag_modified(project, "metadata_json")
        flag_modified(project, "sections_json")
        await db.flush()

        # Log extraction audit
        audit = document_ir.audit
        logger.info(
            f"Extraction Audit for {source_label}: "
            f"Pages={audit.total_pages}, "
            f"Sections={audit.total_sections}, "
            f"Paragraphs={audit.total_paragraphs}, "
            f"Figures={audit.extracted_figures}/{audit.total_figures}, "
            f"Tables={audit.extracted_tables}/{audit.total_tables}, "
            f"Equations={audit.extracted_equations}/{audit.total_equations}, "
            f"Authors={audit.extracted_authors}, "
            f"References={audit.extracted_references}, "
            f"Complete={audit.is_complete}"
        )
        if audit.warnings:
            for w in audit.warnings:
                logger.warning(f"  Audit Warning: {w}")

    async def reextract_document(self, db: AsyncSession, project_id: str, document_id: str):
        """Re-run structural extraction on an already-uploaded document.

        Parsing only happens once, at upload time, and gets cached into the
        project's metadata/sections — re-classifying or regenerating never
        touches the parser again, so extraction fixes never show up for an
        already-uploaded document until it's re-parsed. This lets a user
        pick that back up without deleting and re-uploading the file.
        """
        doc = await db.get(Document, document_id)
        if not doc or doc.project_id != project_id:
            raise BadRequestError("Document not found in this project")

        ext = Path(doc.filename).suffix.lower()
        if ext == ".pdf":
            document_ir = document_parser.parse_pdf_to_ir(doc.file_path)
        elif ext in (".docx", ".doc"):
            document_ir = docx_parser.parse(doc.file_path)
        else:
            raise BadRequestError(f"Re-extraction isn't supported for '{ext}' files")

        # Best-effort lightweight-model fallback for whatever few sections
        # the regex classifier still couldn't place — fails open instantly
        # if Ollama isn't running, so this never blocks re-extraction.
        document_ir = await heading_hierarchy.resolve_unknown_categories(document_ir)

        doc.content_text = document_ir.raw_text
        await self._apply_document_ir(db, project_id, document_ir, source_label=doc.original_filename, replace=True)
        return document_ir.audit

    async def upload_document(
        self, db: AsyncSession, project_id: str, file: UploadFile
    ) -> Document:
        """Upload and store a document file, then run multimodal extraction."""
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
        document_ir = None

        if ext == ".pdf":
            try:
                document_ir = document_parser.parse_pdf_to_ir(storage_path)
                content_text = document_ir.raw_text
                if len(content_text.strip()) < 100:
                    is_scanned = True
            except Exception as e:
                logger.error(f"PDF extraction failed: {e}")
                is_scanned, content_text = await self._check_if_scanned_pdf(storage_path)

        elif ext in [".docx", ".doc"]:
            try:
                document_ir = docx_parser.parse(storage_path)
                content_text = document_ir.raw_text
            except Exception as e:
                logger.error(f"DOCX extraction failed: {e}")
                # Fallback to naive extraction
                try:
                    import docx
                    doc_file = docx.Document(storage_path)
                    content_text = "\n".join([p.text for p in doc_file.paragraphs])
                except Exception as e2:
                    logger.error(f"DOCX fallback extraction also failed: {e2}")

        elif ext in [".txt", ".md", ".tex"]:
            try:
                with open(storage_path, "r", encoding="utf-8", errors="ignore") as f:
                    content_text = f.read()
            except Exception as e:
                logger.error(f"Text extraction failed: {e}")

        # ─── Process DocumentIR: save images, update project metadata ───
        if document_ir and not is_scanned:
            # Best-effort lightweight-model fallback for whatever few
            # sections the regex classifier still couldn't place — fails
            # open instantly if Ollama isn't running, so this never blocks
            # upload.
            document_ir = await heading_hierarchy.resolve_unknown_categories(document_ir)
            await self._apply_document_ir(db, project_id, document_ir, source_label=file.filename)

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
