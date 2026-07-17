import asyncio
from app.core.db import SessionLocal
from app.models.project import Project
from app.models.image import Image
from sqlalchemy.future import select

async def test():
    async with SessionLocal() as db:
        res = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = res.scalar_one_or_none()
        if not project:
            print("No project found")
            return
            
        print(f"Project ID: {project.id}")
        
        res = await db.execute(select(Image).where(Image.project_id == project.id))
        images = res.scalars().all()
        print(f"Number of images: {len(images)}")
        for img in images:
            print(f"Image: {img.original_filename} at {img.file_path}")

asyncio.run(test())
