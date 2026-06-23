"""Template management endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.template import (
    TemplateResponse,
    JournalTemplateResponse,
    SaveTemplateRequest,
    SavedTemplateResponse,
)
from app.services.template_service import template_service

router = APIRouter()


@router.get("", response_model=list[TemplateResponse])
async def list_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all available templates."""
    templates = await template_service.get_all_templates(db)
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
