"""Reference model for BibTeX bibliography entries."""

import uuid

from sqlalchemy import String, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Reference(Base, TimestampMixin):
    __tablename__ = "references"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), nullable=False)
    bibtex_key: Mapped[str] = mapped_column(String(255), nullable=False)
    bibtex_entry: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    authors: Mapped[str | None] = mapped_column(Text, nullable=True)
    year: Mapped[str | None] = mapped_column(String(10), nullable=True)
    journal: Mapped[str | None] = mapped_column(String(500), nullable=True)
    citation_style: Mapped[str] = mapped_column(String(50), default="ieee")
    entry_type: Mapped[str] = mapped_column(
        String(50), default="article"
    )  # article, inproceedings, book, etc.

    # Relationships
    project = relationship("Project", back_populates="references")
