import asyncio
from app.db import async_session_factory
from app.services.project_service import project_service

async def main():
    async with async_session_factory() as db:
        user_id = "test_user_id" # wait, we need the actual user_id
        
        # let's just use the repo
        from app.repositories.project_repo import project_repo
        
        projects = await project_repo.get_all(db, limit=1)
        if projects:
            p = projects[0]
            print(f"Deleting project {p.id}")
            try:
                res = await project_repo.delete(db, p.id)
                print(f"Deleted: {res}")
                await db.commit()
            except Exception as e:
                print(f"Error: {e}")

asyncio.run(main())
