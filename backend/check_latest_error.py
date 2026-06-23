import asyncio
from app.db import async_session_factory
from app.models import GeneratedLatex, Project
from sqlalchemy.future import select

async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(GeneratedLatex).order_by(GeneratedLatex.created_at.desc()).limit(1))
        gen = result.scalars().first()
        
        if gen:
            print("Status:", gen.compilation_status)
            if gen.compilation_log:
                print("Log Snippet:")
                print(gen.compilation_log[-2000:])
            else:
                print("No log")
        else:
            print("No records")

asyncio.run(main())
