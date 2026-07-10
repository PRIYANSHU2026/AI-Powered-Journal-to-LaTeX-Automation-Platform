"""Template model for LaTeX document templates."""

import uuid

from sqlalchemy import String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Template(Base, TimestampMixin):
    __tablename__ = "templates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    journal_type: Mapped[str] = mapped_column(
        String(100), nullable=False
    )  # ieee, springer, acm, elsevier, nature, custom
    documentclass: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    packages: Mapped[list | None] = mapped_column(JSON, nullable=True)
    citation_style: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bibliography_style: Mapped[str | None] = mapped_column(String(100), nullable=True)
    page_layout: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    author_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_builtin: Mapped[bool] = mapped_column(default=True)
    template_code: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- New fields for Template Knowledge Engine ---
    knowledge_graph: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subject_area: Mapped[str | None] = mapped_column(String(255), nullable=True)
    version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    owner_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    # Relationships
    projects = relationship("Project", back_populates="template")
    saved_templates = relationship("SavedTemplate", back_populates="template", cascade="all, delete-orphan")
