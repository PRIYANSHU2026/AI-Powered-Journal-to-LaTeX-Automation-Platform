"""Project management service."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ForbiddenError
from app.repositories.project_repo import project_repo
from app.schemas.project import ProjectCreate, ProjectUpdate


class ProjectService:
    """Business logic for project management."""

    async def create_project(
        self, db: AsyncSession, user_id: str, data: ProjectCreate
    ):
        """Create a new project."""
        project = await project_repo.create(
            db,
            user_id=user_id,
            title=data.title,
            description=data.description,
            template_id=data.template_id,
            journal_template_id=data.journal_template_id,
        )
        return await project_repo.get_with_relations(db, project.id)

    async def get_project(self, db: AsyncSession, project_id: str, user_id: str):
        """Get a project with authorization check."""
        project = await project_repo.get_with_relations(db, project_id)
        if not project:
            raise NotFoundError("Project not found")
        if project.user_id != user_id:
            raise ForbiddenError("Not authorized to access this project")
        return project

    async def get_user_projects(self, db: AsyncSession, user_id: str, skip: int = 0, limit: int = 50):
        """List all projects for a user."""
        return await project_repo.get_user_projects(db, user_id, skip, limit)

    async def update_project(
        self, db: AsyncSession, project_id: str, user_id: str, data: ProjectUpdate
    ):
        """Update project details."""
        project = await project_repo.get_by_id(db, project_id)
        if not project:
            raise NotFoundError("Project not found")
        if project.user_id != user_id:
            raise ForbiddenError("Not authorized to modify this project")

        updated = await project_repo.update(
            db,
            project_id,
            **data.model_dump(exclude_unset=True),
        )
        return await project_repo.get_with_relations(db, project_id)

    async def delete_project(self, db: AsyncSession, project_id: str, user_id: str):
        """Delete a project."""
        project = await project_repo.get_by_id(db, project_id)
        if not project:
            raise NotFoundError("Project not found")
        if project.user_id != user_id:
            raise ForbiddenError("Not authorized to delete this project")
        return await project_repo.delete(db, project_id)

    async def save_project(
        self, db: AsyncSession, project_id: str, user_id: str, name: str, description: str | None = None
    ):
        """Save/bookmark a project."""
        project = await project_repo.get_by_id(db, project_id)
        if not project:
            raise NotFoundError("Project not found")
        return await project_repo.save_project(db, project_id, user_id, name, description)

    async def get_saved_projects(self, db: AsyncSession, user_id: str):
        """Get user's saved projects."""
        return await project_repo.get_saved_projects(db, user_id)

    async def get_versions(self, db: AsyncSession, project_id: str, user_id: str):
        """Get version history for a project."""
        project = await project_repo.get_by_id(db, project_id)
        if not project:
            raise NotFoundError("Project not found")
        if project.user_id != user_id:
            raise ForbiddenError("Not authorized to access this project")
        return await project_repo.get_versions(db, project_id)

    async def create_version(
        self,
        db: AsyncSession,
        project_id: str,
        user_id: str,
        latex_content: str,
        bibtex_content: str | None = None,
        change_description: str | None = None,
    ):
        """Create a version snapshot."""
        project = await project_repo.get_by_id(db, project_id)
        if not project:
            raise NotFoundError("Project not found")
        if project.user_id != user_id:
            raise ForbiddenError("Not authorized to modify this project")
        return await project_repo.create_version(
            db, project_id, latex_content, bibtex_content, change_description
        )


project_service = ProjectService()
