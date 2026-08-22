import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import async_session_maker
from app.services.upload_service import upload_service
import os

class MockUploadFile:
    def __init__(self, filename):
        self.filename = filename
        self.content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        self.file = open(filename, "rb")
        
    async def read(self, size=-1):
        return self.file.read(size)
        
    def close(self):
        self.file.close()

async def main():
    async with async_session_maker() as db:
        # Get the first project
        from app.models.project import Project
        from sqlalchemy import select
        result = await db.execute(select(Project).limit(1))
        project = result.scalar_one_or_none()
        
        if not project:
            print("No project found!")
            return
            
        path = "./storage/uploads/f41f3706-5846-4ff6-ba1d-9dd71873726f/documents/33dd38cd7d074180b657bf8d3caf2384_ Predicting Enzyme Property Alterations- A Machine Learning        Approach to Analyzing Single Mutations .docx"
        file = MockUploadFile(path)
        
        doc = await upload_service.upload_document(db, project.id, file)
        
        # Refresh project
        result = await db.execute(select(Project).where(Project.id == project.id))
        project = result.scalar_one_or_none()
        
        print("Metadata keys:", project.metadata_json.keys())
        print("Sections keys:", project.sections_json.keys())
        print("Figures in sections:", len(project.sections_json.get("figures", [])))
        print("Tables in sections:", len(project.sections_json.get("tables", [])))

asyncio.run(main())
