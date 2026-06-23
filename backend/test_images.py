import asyncio
from app.db import async_session_factory
from app.models import Project
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = result.scalars().first()
        
        result2 = await db.execute(select(Project).where(Project.id == project.id).options(selectinload(Project.images)))
        project_full = result2.scalar_one_or_none()
        
        for img in project_full.images:
            print("File path:", img.file_path)
            print("Original filename:", img.original_filename)
            print("Filename:", img.filename)

asyncio.run(main())
