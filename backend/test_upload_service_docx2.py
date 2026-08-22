import asyncio
from app.db.session import async_session_factory
from app.services.upload_service import upload_service
from fastapi import UploadFile
import io

async def main():
    async with async_session_factory() as db:
        # Create a mock project first using repo to skip user validation
        from app.repositories.project_repo import project_repo
        project = await project_repo.create(db, user_id="test_user", title="Test Upload DOCX")
        await db.commit()
        
        path = "./storage/uploads/f41f3706-5846-4ff6-ba1d-9dd71873726f/documents/33dd38cd7d074180b657bf8d3caf2384_ Predicting Enzyme Property Alterations- A Machine Learning        Approach to Analyzing Single Mutations .docx"
        
        # Open DOCX
        with open(path, "rb") as f:
            docx_bytes = f.read()
            
        file = UploadFile(filename="test.docx", file=io.BytesIO(docx_bytes))
        
        doc = await upload_service.upload_document(db, project.id, file)
        await db.commit()
        
        # Check DB
        project_updated = await project_repo.get_by_id(db, project.id)
        if project_updated:
            print("Metadata keys:", project_updated.metadata_json.keys() if project_updated.metadata_json else None)
            print("Sections keys:", project_updated.sections_json.keys() if project_updated.sections_json else None)
            if project_updated.sections_json and "figures" in project_updated.sections_json:
                print(f"Figures count: {len(project_updated.sections_json['figures'])}")
            else:
                print("NO FIGURES IN SECTIONS_JSON")

if __name__ == "__main__":
    asyncio.run(main())
