"""Project repository for project CRUD and queries."""

from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.project import Project
from app.models.project_version import ProjectVersion
from app.models.saved_project import SavedProject
from app.repositories.base import BaseRepository


class ProjectRepository(BaseRepository[Project]):
    def __init__(self):
        super().__init__(Project)

    async def get_user_projects(
        self, db: AsyncSession, user_id: str, skip: int = 0, limit: int = 50
    ) -> list[Project]:
        """Get all projects for a user, ordered by last updated."""
        result = await db.execute(
            select(Project)
            .where(Project.user_id == user_id)
            .order_by(desc(Project.updated_at))
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_with_relations(self, db: AsyncSession, project_id: str) -> Project | None:
        """Get a project with all related entities loaded."""
        result = await db.execute(
            select(Project)
            .where(Project.id == project_id)
            .options(
                selectinload(Project.documents),
                selectinload(Project.images),
                selectinload(Project.references),
                selectinload(Project.generated_latex),
            )
        )
        return result.scalar_one_or_none()

    async def get_versions(
        self, db: AsyncSession, project_id: str
    ) -> list[ProjectVersion]:
        """Get all versions of a project."""
        result = await db.execute(
            select(ProjectVersion)
            .where(ProjectVersion.project_id == project_id)
            .order_by(desc(ProjectVersion.version_number))
        )
        return list(result.scalars().all())

    async def create_version(
        self,
        db: AsyncSession,
        project_id: str,
        latex_content: str,
        bibtex_content: str | None = None,
        change_description: str | None = None,
    ) -> ProjectVersion:
        """Create a new version snapshot."""
        # Get next version number
        result = await db.execute(
            select(ProjectVersion)
            .where(ProjectVersion.project_id == project_id)
            .order_by(desc(ProjectVersion.version_number))
            .limit(1)
        )
        latest = result.scalar_one_or_none()
        next_version = (latest.version_number + 1) if latest else 1

        version = ProjectVersion(
            project_id=project_id,
            version_number=next_version,
            latex_content=latex_content,
            bibtex_content=bibtex_content,
            change_description=change_description,
        )
        db.add(version)
        await db.flush()
        await db.refresh(version)
        return version

    async def get_saved_projects(
        self, db: AsyncSession, user_id: str
    ) -> list[SavedProject]:
        """Get user's saved/bookmarked projects."""
        result = await db.execute(
            select(SavedProject)
            .where(SavedProject.user_id == user_id)
            .order_by(desc(SavedProject.saved_at))
        )
        return list(result.scalars().all())

    async def save_project(
        self,
        db: AsyncSession,
        project_id: str,
        user_id: str,
        name: str,
        description: str | None = None,
    ) -> SavedProject:
        """Save/bookmark a project."""
        saved = SavedProject(
            project_id=project_id,
            user_id=user_id,
            name=name,
            description=description,
        )
        db.add(saved)
        await db.flush()
        await db.refresh(saved)
        return saved


project_repo = ProjectRepository()
