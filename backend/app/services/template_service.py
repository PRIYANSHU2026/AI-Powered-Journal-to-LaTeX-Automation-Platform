"""Template management service."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.repositories.template_repo import template_repo


class TemplateService:
    """Business logic for template management."""

    async def get_all_templates(self, db: AsyncSession):
        """Get all available templates."""
        return await template_repo.get_builtin_templates(db)

    async def get_template(self, db: AsyncSession, template_id: str):
        """Get a template by ID."""
        template = await template_repo.get_by_id(db, template_id)
        if not template:
            raise NotFoundError("Template not found")
        return template

    async def get_template_by_journal(self, db: AsyncSession, journal_type: str):
        """Get template by journal type."""
        template = await template_repo.get_by_journal_type(db, journal_type)
        if not template:
            raise NotFoundError(f"No template found for journal type: {journal_type}")
        return template

    async def get_journal_templates(self, db: AsyncSession):
        """Get all journal templates."""
        return await template_repo.get_journal_templates(db)

    async def get_saved_templates(self, db: AsyncSession, user_id: str):
        """Get user's saved templates."""
        return await template_repo.get_saved_templates(db, user_id)

    async def save_template(
        self,
        db: AsyncSession,
        user_id: str,
        template_id: str,
        name: str,
        custom_config: dict | None = None,
    ):
        """Save a template for a user."""
        template = await template_repo.get_by_id(db, template_id)
        if not template:
            raise NotFoundError("Template not found")
        return await template_repo.save_template(
            db, user_id, template_id, name, custom_config
        )


template_service = TemplateService()
