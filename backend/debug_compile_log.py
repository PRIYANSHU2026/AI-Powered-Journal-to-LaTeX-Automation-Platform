import asyncio
from app.db import async_session_factory
from app.models import GeneratedLatex
from sqlalchemy.future import select

async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(GeneratedLatex).order_by(GeneratedLatex.created_at.desc()).limit(1))
        latex_entry = result.scalars().first()
        print("COMPILATION STATUS:", latex_entry.compilation_status)
        print("COMPILATION LOG (last 2000 chars):")
        print(latex_entry.compilation_log[-2000:] if latex_entry.compilation_log else "NO LOG")

asyncio.run(main())
