"""Template management endpoints."""

from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.template import (
    TemplateResponse,
    TemplateUploadResponse,
    JournalTemplateResponse,
    SaveTemplateRequest,
    SavedTemplateResponse,
    TemplateRenameRequest,
)
from app.services.template_service import template_service

router = APIRouter()


@router.get("", response_model=list[TemplateResponse])
async def list_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all templates visible to the current user (built-in + user-owned)."""
    templates = await template_service.get_all_for_user(db, current_user.id)
    return [TemplateResponse.model_validate(t) for t in templates]


@router.get("/journal", response_model=list[JournalTemplateResponse])
async def list_journal_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all journal templates."""
    templates = await template_service.get_journal_templates(db)
    return [JournalTemplateResponse.model_validate(t) for t in templates]


@router.get("/saved", response_model=list[SavedTemplateResponse])
async def list_saved_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List user's saved templates."""
    saved = await template_service.get_saved_templates(db, current_user.id)
    return [SavedTemplateResponse.model_validate(s) for s in saved]


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(
    template_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a template by ID."""
    template = await template_service.get_template(db, template_id)
    return TemplateResponse.model_validate(template)


@router.post("/save", response_model=SavedTemplateResponse)
async def save_template(
    data: SaveTemplateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save a template for the current user."""
    saved = await template_service.save_template(
        db, current_user.id, data.template_id, data.name, data.custom_config
    )
    return SavedTemplateResponse.model_validate(saved)


@router.post("/upload", response_model=TemplateUploadResponse)
async def upload_template(
    file: UploadFile = File(...),
    name: str = Form(None),
    model_name: str = Form(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a template package (.zip, .tex, .cls, .sty) for analysis.

    The system will extract, parse, and build a Template Knowledge Graph.
    """
    file_bytes = await file.read()
    template = await template_service.upload_template(
        db, file_bytes, file.filename, current_user.id, name, model_name
    )
    return TemplateUploadResponse.model_validate(template)


@router.put("/{template_id}/rename", response_model=TemplateResponse)
async def rename_template(
    template_id: str,
    data: TemplateRenameRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rename a user-owned template."""
    template = await template_service.rename_template(
        db, template_id, data.name, current_user.id
    )
    return TemplateResponse.model_validate(template)


@router.delete("/{template_id}")
async def delete_template(
    template_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a user-owned template."""
    await template_service.delete_template(db, template_id, current_user.id)
    return {"detail": "Template deleted"}
