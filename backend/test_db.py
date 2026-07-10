import asyncio
from app.db import async_session_factory
from sqlalchemy import select
from app.models.document import Document

async def main():
    async with async_session_factory() as db:
        res = await db.execute(select(Document))
        docs = res.scalars().all()
        for d in docs:
            print(f"File Path: {d.file_path}")

asyncio.run(main())
