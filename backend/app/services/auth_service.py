"""Authentication service."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user_repo import user_repo
from app.schemas.auth import TokenResponse, UserRegister, UserResponse


class AuthService:
    """Handles user registration and authentication."""

    async def register(self, db: AsyncSession, data: UserRegister) -> TokenResponse:
        """Register a new user and return a JWT token."""
        existing = await user_repo.get_by_email(db, data.email)
        if existing:
            raise ConflictError("Email already registered")

        user = await user_repo.create(
            db,
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
        )

        token = create_access_token({"sub": user.id, "email": user.email})
        return TokenResponse(
            access_token=token,
            user=UserResponse.model_validate(user),
        )

    async def login(self, db: AsyncSession, email: str, password: str) -> TokenResponse:
        """Authenticate user and return a JWT token."""
        user = await user_repo.get_by_email(db, email)
        if not user or not verify_password(password, user.hashed_password):
            raise UnauthorizedError("Invalid email or password")

        if not user.is_active:
            raise UnauthorizedError("Account is deactivated")

        token = create_access_token({"sub": user.id, "email": user.email})
        return TokenResponse(
            access_token=token,
            user=UserResponse.model_validate(user),
        )

    async def get_current_user(self, db: AsyncSession, user_id: str) -> User:
        """Get the current authenticated user."""
        user = await user_repo.get_by_id(db, user_id)
        if not user:
            raise UnauthorizedError("User not found")
        return user


auth_service = AuthService()
