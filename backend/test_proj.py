import asyncio
from app.db import async_session_factory
from sqlalchemy.orm import selectinload
from sqlalchemy import select
from app.models.project import Project
from app.repositories.project_repo import project_repo

async def main():
    async with async_session_factory() as db:
        projects = await project_repo.get_all(db, limit=1)
        if projects:
            p = projects[0]
            print(f"Project: {p.id}")
            # get by id via repo
            p_full = await project_repo.get_by_id(db, p.id)
            print(f"Has documents: {hasattr(p_full, 'documents')}")
            
            # test router response
            stmt = select(Project).options(selectinload(Project.documents)).where(Project.id == p.id)
            res = await db.execute(stmt)
            p_eager = res.scalar_one_or_none()
            print(f"Documents length (eager): {len(p_eager.documents) if p_eager and p_eager.documents else 0}")
            if p_eager and p_eager.documents:
                for doc in p_eager.documents:
                    print(f"Doc file type: {doc.file_type}")
                    print(f"Doc path: {doc.file_path}")

asyncio.run(main())
