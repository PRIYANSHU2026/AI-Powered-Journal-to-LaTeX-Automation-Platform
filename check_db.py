import asyncio
import json
from sqlalchemy.future import select
from app.db import async_session_factory
from app.models.project import Project

async def check():
    async with async_session_factory() as db:
        # Get latest project
        stmt = select(Project).order_by(Project.created_at.desc()).limit(1)
        res = await db.execute(stmt)
        p = res.scalars().first()
        if not p:
            print("No project found.")
            return
            
        print(f"Project: {p.id}")
        sections_json = p.sections_json or {}
        figures = sections_json.get("figures", [])
        tables = sections_json.get("tables", [])
        equations = sections_json.get("equations", [])
        
        print(f"Figures: {len(figures)}")
        print(f"Tables: {len(tables)}")
        print(f"Equations: {len(equations)}")

if __name__ == "__main__":
    asyncio.run(check())
