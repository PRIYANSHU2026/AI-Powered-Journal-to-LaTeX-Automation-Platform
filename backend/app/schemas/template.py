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
    knowledge_graph: dict | None = None
    original_filename: str | None = None
    publisher: str | None = None
    subject_area: str | None = None
    version: str | None = None
    owner_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TemplateUploadResponse(BaseModel):
    """Response returned after uploading and analyzing a template."""
    id: str
    name: str
    journal_type: str
    documentclass: str
    description: str | None
    packages: list | None
    citation_style: str | None
    bibliography_style: str | None
    publisher: str | None
    subject_area: str | None
    version: str | None
    original_filename: str | None
    knowledge_graph: dict | None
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


class TemplateRenameRequest(BaseModel):
    """Rename a template."""
    name: str
