import asyncio
from app.db.session import async_session_factory
from app.services.upload_service import upload_service
from fastapi import UploadFile
import io

async def main():
    async with async_session_factory() as db:
        # Create a mock project first using repo to skip user validation
        from app.repositories.project_repo import project_repo
        project = await project_repo.create(db, user_id="test_user", title="Test Upload")
        await db.commit()
        
        # Open PDF
        with open("/Users/priyanshutiwari/.gemini/antigravity-ide/brain/8edbc2c2-e90e-4036-8f4f-a4d6f6ed2c6f/.user_uploaded/media_1787277566837.pdf", "rb") as f:
            pdf_bytes = f.read()
            
        file = UploadFile(filename="test.pdf", file=io.BytesIO(pdf_bytes))
        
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
