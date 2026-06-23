"""SavedTemplate model for user-saved custom templates."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import String, ForeignKey, JSON, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class SavedTemplate(Base):
    __tablename__ = "saved_templates"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    template_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("templates.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    custom_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    saved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    user = relationship("User", back_populates="saved_templates")
    template = relationship("Template", back_populates="saved_templates")
