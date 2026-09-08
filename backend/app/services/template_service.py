"""Template management service."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, BadRequestError
from app.repositories.template_repo import template_repo
from app.services.template_analyzer import analyze_and_store_template, delete_template_files


class TemplateService:
    """Business logic for template management."""

    async def get_all_templates(self, db: AsyncSession):
        """Get all available built-in templates."""
        return await template_repo.get_builtin_templates(db)

    async def get_all_for_user(self, db: AsyncSession, user_id: str):
        """Get all templates visible to a user (built-in + owned)."""
        return await template_repo.get_all_for_user(db, user_id)

    async def get_user_templates(self, db: AsyncSession, user_id: str):
        """Get only templates uploaded by a specific user."""
        return await template_repo.get_user_templates(db, user_id)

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

    async def upload_template(
        self,
        db: AsyncSession,
        file_bytes: bytes,
        filename: str,
        user_id: str,
        custom_name: str | None = None,
        model_name: str | None = None,
    ):
        """Upload, analyze, and store a new template."""
        return await analyze_and_store_template(
            db, file_bytes, filename, user_id, custom_name, model_name
        )

    async def rename_template(
        self, db: AsyncSession, template_id: str, new_name: str, user_id: str
    ):
        """Rename a user-owned template."""
        template = await template_repo.get_by_id(db, template_id)
        if not template:
            raise NotFoundError("Template not found")
        if template.is_builtin:
            raise BadRequestError("Cannot rename built-in templates")
        if template.owner_id and template.owner_id != user_id:
            raise BadRequestError("You do not own this template")
        return await template_repo.update(db, template_id, name=new_name)

    async def delete_template(
        self, db: AsyncSession, template_id: str, user_id: str
    ):
        """Delete a user-owned template."""
        template = await template_repo.get_by_id(db, template_id)
        if not template:
            raise NotFoundError("Template not found")
        if template.is_builtin:
            raise BadRequestError("Cannot delete built-in templates")
        if template.owner_id and template.owner_id != user_id:
            raise BadRequestError("You do not own this template")
        # Remove files from disk
        await delete_template_files(template.file_path)
        # Remove from DB
        await template_repo.delete(db, template_id)
        return True


template_service = TemplateService()
