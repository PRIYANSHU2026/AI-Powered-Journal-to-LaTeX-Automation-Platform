import requests

url = "http://localhost:8000/api/v1/projects/59ea97d2-1bcb-4eab-81a6-0a99887c4c26"
# Wait, this requires authentication.
# I will use a dummy auth token or check the raw router locally.
import asyncio
from app.db import async_session_factory
from app.repositories.project_repo import project_repo
from app.schemas.project import ProjectResponse

async def main():
    async with async_session_factory() as db:
        p = await project_repo.get_with_relations(db, "59ea97d2-1bcb-4eab-81a6-0a99887c4c26")
        if p:
            try:
                response = ProjectResponse.model_validate(p)
                print("Success")
                print("Documents:", response.documents)
            except Exception as e:
                print("Error during validation:", e)

asyncio.run(main())
