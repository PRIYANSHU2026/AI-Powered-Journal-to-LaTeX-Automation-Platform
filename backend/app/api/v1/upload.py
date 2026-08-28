"""File upload endpoints."""

from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.document import DocumentResponse
from app.schemas.latex import ImageResponse
from app.services.upload_service import upload_service

router = APIRouter()


@router.post("/files")
async def upload_files(
    project_id: str = Form(...),
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload multiple files to a project (documents and images)."""
    result = await upload_service.upload_files(db, project_id, files)
    return {
        "message": f"Uploaded {len(result['documents'])} documents and {len(result['images'])} images",
        "documents": [DocumentResponse.model_validate(d) for d in result["documents"]],
        "images": [ImageResponse.model_validate(i) for i in result["images"]],
        "errors": result["errors"],
    }


@router.post("/document")
async def upload_document(
    project_id: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a single document file."""
    doc = await upload_service.upload_document(db, project_id, file)
    return DocumentResponse.model_validate(doc)


@router.post("/document/{document_id}/reextract")
async def reextract_document(
    document_id: str,
    project_id: str = Form(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Re-run structural extraction on an already-uploaded document.

    Use this after an extraction/parsing fix instead of deleting and
    re-uploading the file — "Re-classify" alone only re-groups already
    cached data, it never re-parses the source PDF.
    """
    from app.services.project_service import project_service
    await project_service.get_project(db, project_id, current_user.id)  # ownership check
    audit = await upload_service.reextract_document(db, project_id, document_id)
    return {"message": "Document re-extracted", "audit": audit.model_dump() if audit else None}


@router.post("/image")
async def upload_image(
    project_id: str = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a single image file."""
    img = await upload_service.upload_image(db, project_id, file)
    return ImageResponse.model_validate(img)
