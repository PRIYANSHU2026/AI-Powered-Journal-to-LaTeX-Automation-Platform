"""Reference repository -- persists the structured references produced by
a style-aware generation (see app.agents.reference_agent.build_reference_context)
as individual Reference rows, one per \\bibitem entry.
"""

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reference import Reference
from app.repositories.base import BaseRepository


class ReferenceRepository(BaseRepository[Reference]):
    def __init__(self):
        super().__init__(Reference)

    async def replace_for_project(
        self, db: AsyncSession, project_id: str, references: list[Reference]
    ) -> None:
        """Atomically replace every Reference row for a project with a new
        set. Delete-then-insert rather than diff/upsert: a regenerated or
        restyled document has no stable per-reference identity to match
        against across runs other than bibtex_key (itself just the ref's
        extraction-order position, e.g. "ref3"), which can point at a
        completely different paper after the source document changes --
        replacing the whole set atomically is simpler and safer than
        pretending there's an identity to preserve.
        """
        await db.execute(delete(Reference).where(Reference.project_id == project_id))
        for ref in references:
            db.add(ref)
        await db.flush()


reference_repo = ReferenceRepository()
