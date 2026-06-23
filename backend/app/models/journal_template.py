"""JournalTemplate model for journal-specific template files (.cls, .sty, .bst)."""

import uuid

from sqlalchemy import String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class JournalTemplate(Base, TimestampMixin):
    __tablename__ = "journal_templates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    publisher: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cls_file_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    sty_file_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    bst_file_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    sample_tex_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    template_dir: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    config_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_builtin: Mapped[bool] = mapped_column(default=True)
    is_active: Mapped[bool] = mapped_column(default=True)

    # Relationships
    projects = relationship("Project", back_populates="journal_template")
