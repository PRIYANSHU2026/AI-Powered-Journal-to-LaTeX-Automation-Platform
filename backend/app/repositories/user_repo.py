"""User repository for authentication and user management."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    def __init__(self):
        super().__init__(User)

    async def get_by_email(self, db: AsyncSession, email: str) -> User | None:
        """Find a user by email address."""
        result = await db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()


user_repo = UserRepository()
