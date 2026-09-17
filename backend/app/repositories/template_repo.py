"""Template repository for template management."""

from sqlalchemy import select, desc, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.template import Template
from app.models.journal_template import JournalTemplate
from app.models.saved_template import SavedTemplate
from app.repositories.base import BaseRepository


class TemplateRepository(BaseRepository[Template]):
    def __init__(self):
        super().__init__(Template)

    async def get_by_journal_type(
        self, db: AsyncSession, journal_type: str
    ) -> Template | None:
        """Get a template by journal type."""
        result = await db.execute(
            select(Template).where(Template.journal_type == journal_type)
        )
        return result.scalar_one_or_none()

    async def resolve(self, db: AsyncSession, identifier: str) -> Template | None:
        """Find the template a client meant by `identifier`, which may be its
        id, its journal_type, or its display name.

        Clients do not all use the same key: the editor passes whatever is in
        its ?template= URL parameter, which is a row id for an uploaded
        template but a journal_type slug for a built-in one. Resolving only
        by id (as the callers used to) found nothing for a built-in slug like
        "acm_manuscript", so the selected template's real code never loaded
        and generation fell through to the stock IEEE default -- every
        journal produced an IEEE Conference paper.

        journal_type and name are not unique columns, so this deliberately
        takes the first match rather than erroring on duplicates; built-ins
        are preferred so a user's copy of a template can never shadow the
        library one for the same slug.
        """
        if not identifier or not str(identifier).strip():
            return None
        ident = str(identifier).strip()

        result = await db.execute(select(Template).where(Template.id == ident))
        row = result.scalars().first()
        if row:
            return row

        for column in (Template.journal_type, Template.name):
            result = await db.execute(
                select(Template)
                .where(column == ident)
                .order_by(Template.is_builtin.desc())
            )
            row = result.scalars().first()
            if row:
                return row
        return None

    async def get_builtin_templates(self, db: AsyncSession) -> list[Template]:
        """Get all built-in templates."""
        result = await db.execute(
            select(Template).where(Template.is_builtin == True)
        )
        return list(result.scalars().all())

    async def get_all_for_user(
        self, db: AsyncSession, user_id: str
    ) -> list[Template]:
        """Get all templates visible to a user (built-in + user-owned)."""
        result = await db.execute(
            select(Template)
            .where(
                or_(
                    Template.is_builtin == True,
                    Template.owner_id == user_id,
                )
            )
            .order_by(desc(Template.created_at))
        )
        return list(result.scalars().all())

    async def get_user_templates(
        self, db: AsyncSession, user_id: str
    ) -> list[Template]:
        """Get only user-uploaded templates."""
        result = await db.execute(
            select(Template)
            .where(Template.owner_id == user_id)
            .order_by(desc(Template.created_at))
        )
        return list(result.scalars().all())

    async def get_journal_templates(self, db: AsyncSession) -> list[JournalTemplate]:
        """Get all journal templates."""
        result = await db.execute(
            select(JournalTemplate)
            .where(JournalTemplate.is_active == True)
            .order_by(JournalTemplate.name)
        )
        return list(result.scalars().all())

    async def get_journal_template_by_id(
        self, db: AsyncSession, template_id: str
    ) -> JournalTemplate | None:
        """Get a journal template by ID."""
        result = await db.execute(
            select(JournalTemplate).where(JournalTemplate.id == template_id)
        )
        return result.scalar_one_or_none()

    async def get_saved_templates(
        self, db: AsyncSession, user_id: str
    ) -> list[SavedTemplate]:
        """Get user's saved templates."""
        result = await db.execute(
            select(SavedTemplate)
            .where(SavedTemplate.user_id == user_id)
            .order_by(desc(SavedTemplate.saved_at))
        )
        return list(result.scalars().all())

    async def save_template(
        self,
        db: AsyncSession,
        user_id: str,
        template_id: str,
        name: str,
        custom_config: dict | None = None,
    ) -> SavedTemplate:
        """Save a template for a user."""
        saved = SavedTemplate(
            user_id=user_id,
            template_id=template_id,
            name=name,
            custom_config=custom_config,
        )
        db.add(saved)
        await db.flush()
        await db.refresh(saved)
        return saved


template_repo = TemplateRepository()
