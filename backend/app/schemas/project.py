"""Project schemas."""

from datetime import datetime

from pydantic import BaseModel


class ProjectCreate(BaseModel):
    """Create a new project."""
    title: str = "Untitled Project"
    description: str | None = None
    template_id: str | None = None
    journal_template_id: str | None = None


class ProjectUpdate(BaseModel):
    """Update project details."""
    title: str | None = None
    description: str | None = None
    template_id: str | None = None
    journal_template_id: str | None = None
    status: str | None = None


from app.schemas.document import DocumentResponse
from app.schemas.latex import ImageResponse

class ProjectResponse(BaseModel):
    """Project data response."""
    id: str
    user_id: str
    title: str
    description: str | None
    status: str
    template_id: str | None
    journal_template_id: str | None
    sections_json: dict | None
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentResponse] | None = None
    images: list[ImageResponse] | None = None

    model_config = {"from_attributes": True}


class ProjectListResponse(BaseModel):
    """Simplified project for list views."""
    id: str
    title: str
    status: str
    template_id: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProjectVersionResponse(BaseModel):
    """Project version data."""
    id: str
    project_id: str
    version_number: int
    latex_content: str
    bibtex_content: str | None
    change_description: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SaveProjectRequest(BaseModel):
    """Save project request."""
    name: str
    description: str | None = None


class SavedProjectResponse(BaseModel):
    """Saved project response."""
    id: str
    project_id: str
    name: str
    description: str | None
    saved_at: datetime

    model_config = {"from_attributes": True}
