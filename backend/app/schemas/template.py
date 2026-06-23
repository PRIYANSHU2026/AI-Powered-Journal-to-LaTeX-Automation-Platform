"""Template schemas."""

from datetime import datetime

from pydantic import BaseModel


class TemplateResponse(BaseModel):
    """Template data response."""
    id: str
    name: str
    journal_type: str
    documentclass: str
    description: str | None
    packages: list | None
    citation_style: str | None
    bibliography_style: str | None
    is_builtin: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class JournalTemplateResponse(BaseModel):
    """Journal template response."""
    id: str
    name: str
    publisher: str
    description: str | None
    is_builtin: bool
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class SaveTemplateRequest(BaseModel):
    """Save template request."""
    template_id: str
    name: str
    custom_config: dict | None = None


class SavedTemplateResponse(BaseModel):
    """Saved template response."""
    id: str
    user_id: str
    template_id: str
    name: str
    custom_config: dict | None
    saved_at: datetime

    model_config = {"from_attributes": True}
