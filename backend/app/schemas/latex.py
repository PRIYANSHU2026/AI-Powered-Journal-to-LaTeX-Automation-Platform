"""LaTeX generation and compilation schemas."""

from datetime import datetime

from pydantic import BaseModel


class GenerateLatexRequest(BaseModel):
    """Request to generate LaTeX from a project."""
    project_id: str
    template_id: str | None = None
    journal_template_id: str | None = None
    options: dict | None = None
    model_name: str | None = None


class GenerateTemplateRequest(BaseModel):
    """Request to generate a journal-specific template."""
    journal_type: str  # ieee, springer, acm, elsevier, nature
    title: str = "Research Paper Title"
    authors: list[str] = []
    abstract: str = ""


class CompileRequest(BaseModel):
    """Request to compile LaTeX to PDF."""
    project_id: str
    latex_content: str | None = None  # If None, use stored content


class GeneratedLatexResponse(BaseModel):
    """Generated LaTeX response."""
    id: str
    project_id: str
    latex_content: str
    bibtex_content: str | None
    compiled_pdf_path: str | None
    compilation_status: str
    compilation_log: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CompileResponse(BaseModel):
    """Compilation result."""
    success: bool
    pdf_path: str | None = None
    log: str | None = None
    errors: list[str] = []
    # True when the FULL document (the user's real, selected template)
    # failed to compile and one or more body sections had to be removed to
    # get ANY PDF out of it. The template itself is never swapped for a
    # different one -- this is still the user's real template, just missing
    # the specific section(s) named in `warnings` that were the fatal cause.
    fallback_used: bool = False
    warnings: list[str] = []


class GenerateCitationsRequest(BaseModel):
    """Request to generate citations."""
    project_id: str
    references_text: str
    citation_style: str = "ieee"


class ReferenceResponse(BaseModel):
    """Reference entry response."""
    id: str
    project_id: str
    bibtex_key: str
    bibtex_entry: str
    title: str | None
    authors: str | None
    year: str | None
    citation_style: str

    model_config = {"from_attributes": True}


class ImageResponse(BaseModel):
    """Image/figure response."""
    id: str
    project_id: str
    filename: str
    original_filename: str
    caption: str | None
    label: str | None
    section: str | None
    figure_number: int | None

    model_config = {"from_attributes": True}


class ExportResponse(BaseModel):
    """Export file response."""
    id: str
    project_id: str
    export_type: str
    file_path: str
    file_size: int | None
    created_at: datetime

    model_config = {"from_attributes": True}
