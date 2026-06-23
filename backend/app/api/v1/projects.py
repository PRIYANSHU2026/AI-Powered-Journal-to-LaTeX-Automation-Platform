"""Project management endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectResponse,
    ProjectListResponse,
    ProjectVersionResponse,
    SaveProjectRequest,
    SavedProjectResponse,
)
from app.schemas.common import MessageResponse
from app.services.project_service import project_service

router = APIRouter()


@router.post("", response_model=ProjectResponse)
async def create_project(
    data: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new project."""
    project = await project_service.create_project(db, current_user.id, data)
    return ProjectResponse.model_validate(project)


@router.get("", response_model=list[ProjectListResponse])
async def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all projects for the current user."""
    projects = await project_service.get_user_projects(db, current_user.id, skip, limit)
    return [ProjectListResponse.model_validate(p) for p in projects]


@router.get("/saved", response_model=list[SavedProjectResponse])
async def list_saved_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List saved/bookmarked projects."""
    saved = await project_service.get_saved_projects(db, current_user.id)
    return [SavedProjectResponse.model_validate(s) for s in saved]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get project details."""
    project = await project_service.get_project(db, project_id, current_user.id)
    return ProjectResponse.model_validate(project)


@router.put("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    data: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update project details."""
    project = await project_service.update_project(db, project_id, current_user.id, data)
    return ProjectResponse.model_validate(project)


@router.delete("/{project_id}", response_model=MessageResponse)
async def delete_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a project."""
    await project_service.delete_project(db, project_id, current_user.id)
    return MessageResponse(message="Project deleted successfully")


@router.post("/{project_id}/save", response_model=SavedProjectResponse)
async def save_project(
    project_id: str,
    data: SaveProjectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save/bookmark a project."""
    saved = await project_service.save_project(
        db, project_id, current_user.id, data.name, data.description
    )
    return SavedProjectResponse.model_validate(saved)


@router.get("/{project_id}/versions", response_model=list[ProjectVersionResponse])
async def list_versions(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get version history for a project."""
    versions = await project_service.get_versions(db, project_id, current_user.id)
    return [ProjectVersionResponse.model_validate(v) for v in versions]
