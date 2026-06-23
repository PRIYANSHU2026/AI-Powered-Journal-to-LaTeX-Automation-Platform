"""GeneratedLatex model for storing generated LaTeX output."""

import uuid

from sqlalchemy import String, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class GeneratedLatex(Base, TimestampMixin):
    __tablename__ = "generated_latex"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id"), nullable=False)
    template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("templates.id"), nullable=True
    )
    latex_content: Mapped[str] = mapped_column(Text, nullable=False)
    bibtex_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    compiled_pdf_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    compilation_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    compilation_status: Mapped[str] = mapped_column(
        String(50), default="pending"
    )  # pending, compiling, success, failed

    # Relationships
    project = relationship("Project", back_populates="generated_latex")
