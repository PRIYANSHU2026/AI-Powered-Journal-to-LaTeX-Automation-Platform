"""Export and download endpoints."""

import os

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.core.exceptions import NotFoundError
from app.services.export_service import export_service

router = APIRouter()


@router.get("/download/{export_id}")
async def download_export(
    export_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Download an exported file (PDF, TEX, ZIP, BIB)."""
    export = await export_service.get_export(db, export_id)

    if not os.path.exists(export.file_path):
        raise NotFoundError("Export file not found on disk")

    # Determine media type
    media_types = {
        "pdf": "application/pdf",
        "tex": "application/x-tex",
        "zip": "application/zip",
        "bib": "application/x-bibtex",
    }
    media_type = media_types.get(export.export_type, "application/octet-stream")

    # Update download count
    export.download_count += 1
    await db.flush()

    return FileResponse(
        path=export.file_path,
        media_type=media_type,
        filename=os.path.basename(export.file_path),
    )


@router.get("/pdf/{project_id}")
async def stream_pdf(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Stream the compiled PDF for a project."""
    from app.services.project_service import project_service

    project = await project_service.get_project(db, project_id, current_user.id)

    # Find the latest compiled PDF
    for gen in reversed(project.generated_latex):
        if gen.compiled_pdf_path and os.path.exists(gen.compiled_pdf_path):
            return FileResponse(
                path=gen.compiled_pdf_path,
                media_type="application/pdf",
                filename=f"{project.title}.pdf",
            )

    raise NotFoundError("No compiled PDF found for this project")
