"""Project model - core entity for each LaTeX conversion job."""

import uuid

from sqlalchemy import String, Text, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Project(Base, TimestampMixin):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False, default="Untitled Project")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), default="created"
    )  # created, processing, completed, failed
    template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("templates.id"), nullable=True
    )
    journal_template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("journal_templates.id"), nullable=True
    )
    sections_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Relationships
    user = relationship("User", back_populates="projects")
    template = relationship("Template", back_populates="projects")
    journal_template = relationship("JournalTemplate", back_populates="projects")
    documents = relationship("Document", back_populates="project", cascade="all, delete-orphan")
    versions = relationship(
        "ProjectVersion", back_populates="project", cascade="all, delete-orphan"
    )
    generated_latex = relationship(
        "GeneratedLatex", back_populates="project", cascade="all, delete-orphan"
    )
    images = relationship("Image", back_populates="project", cascade="all, delete-orphan")
    references = relationship("Reference", back_populates="project", cascade="all, delete-orphan")
    exports = relationship("Export", back_populates="project", cascade="all, delete-orphan")
    saved_projects = relationship(
        "SavedProject", back_populates="project", cascade="all, delete-orphan"
    )
