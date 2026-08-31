"""Export service for generating downloadable files."""

import os
import uuid
import shutil
import zipfile
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import settings
from app.core.exceptions import NotFoundError
from app.models.export import Export
from app.repositories.project_repo import project_repo


class ExportService:
    """Service for creating export packages (PDF, TEX, ZIP, BIB)."""

    async def create_export(
        self,
        db: AsyncSession,
        project_id: str,
        export_type: str,
        content: str | bytes | None = None,
        source_path: str | None = None,
    ) -> Export:
        """Create an export file entry."""
        export_dir = os.path.join(settings.EXPORT_PATH, project_id)
        os.makedirs(export_dir, exist_ok=True)

        export_id = str(uuid.uuid4())
        ext_map = {"pdf": ".pdf", "tex": ".tex", "zip": ".zip", "bib": ".bib"}
        ext = ext_map.get(export_type, ".txt")
        file_path = os.path.join(export_dir, f"{export_id}{ext}")

        file_size = 0
        if source_path and os.path.exists(source_path):
            shutil.copy2(source_path, file_path)
            file_size = os.path.getsize(file_path)
        elif content:
            is_binary = isinstance(content, bytes)
            mode = "wb" if is_binary else "w"
            # encoding is only valid for text mode -- passing it alongside
            # "wb" raises ValueError, so it's conditional here rather than
            # always-on like the other fixes in this pass.
            with open(file_path, mode, encoding=None if is_binary else "utf-8") as f:
                f.write(content)
            file_size = os.path.getsize(file_path)

        export = Export(
            id=export_id,
            project_id=project_id,
            export_type=export_type,
            file_path=file_path,
            file_size=file_size,
        )
        db.add(export)
        await db.flush()
        await db.refresh(export)
        return export

    async def create_zip_export(
        self,
        db: AsyncSession,
        project_id: str,
        latex_content: str,
        bibtex_content: str | None = None,
        image_paths: list[str] | None = None,
    ) -> Export:
        """Create a ZIP export with all project files."""
        export_dir = os.path.join(settings.EXPORT_PATH, project_id)
        os.makedirs(export_dir, exist_ok=True)

        export_id = str(uuid.uuid4())
        zip_path = os.path.join(export_dir, f"{export_id}.zip")

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("main.tex", latex_content)
            if bibtex_content:
                zf.writestr("references.bib", bibtex_content)
            if image_paths:
                for img_path in image_paths:
                    if os.path.exists(img_path):
                        zf.write(img_path, f"figures/{os.path.basename(img_path)}")

        file_size = os.path.getsize(zip_path)

        export = Export(
            id=export_id,
            project_id=project_id,
            export_type="zip",
            file_path=zip_path,
            file_size=file_size,
        )
        db.add(export)
        await db.flush()
        await db.refresh(export)
        return export

    async def get_export(self, db: AsyncSession, export_id: str) -> Export:
        """Get an export by ID."""
        from sqlalchemy import select

        result = await db.execute(
            select(Export).where(Export.id == export_id)
        )
        export = result.scalar_one_or_none()
        if not export:
            raise NotFoundError("Export not found")
        return export


export_service = ExportService()
