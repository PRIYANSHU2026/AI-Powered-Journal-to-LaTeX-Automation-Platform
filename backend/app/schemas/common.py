"""Common schema types used across the application."""

from pydantic import BaseModel


class MessageResponse(BaseModel):
    """Generic message response."""
    message: str
    success: bool = True


class PaginatedResponse(BaseModel):
    """Paginated list response."""
    items: list
    total: int
    page: int
    page_size: int
    total_pages: int


class TaskStatusResponse(BaseModel):
    """Background task status response."""
    task_id: str
    status: str  # pending, processing, completed, failed
    progress: float = 0.0
    message: str | None = None
    result: dict | None = None
