"""Database session management with dual SQLite/PostgreSQL support."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import settings

# Create engine based on DB_TYPE
if settings.DB_TYPE == "sqlite":
    engine = create_async_engine(
        settings.db_url,
        echo=settings.DEBUG,
        connect_args={"check_same_thread": False},  # SQLite-specific
    )
else:
    engine = create_async_engine(
        settings.db_url,
        echo=settings.DEBUG,
        pool_size=20,
        max_overflow=10,
        pool_pre_ping=True,
    )

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncSession:
    """Dependency that provides a database session."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
