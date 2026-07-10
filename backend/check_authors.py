import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select
from app.db import Base
from app.models.project import Project
from app.services.template_filler import fill_template
import re
import json

async def main():
    engine = create_async_engine("sqlite+aiosqlite:///autolatex.db")
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    async with async_session() as db:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = result.scalars().first()
        
        if not project:
            print("No project found.")
            return
            
        metadata = project.sections_json
        
        sections = metadata.get("sections") or []
        ext_authors = len([s for s in sections if (s.get("type") or "").lower() == "author"])
        if ext_authors == 0 and metadata.get("authors"):
            raw_authors = str(metadata.get("authors", ""))
            names = []
            for line in raw_authors.split('\n'):
                if '@' in line and len(line) < 60: continue
                if re.search(r'department|university|institute|college|school of', line, re.IGNORECASE): continue
                cleaned = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\d,\s]+$', '', line).strip()
                cleaned = re.sub(r'^[\d¹²³⁴⁵⁶⁷⁸⁹⁰\s]+', '', cleaned).strip()
                if cleaned and len(cleaned) < 50 and not re.search(r'department|email|university', cleaned, re.IGNORECASE):
                    names.append(cleaned)
            ext_authors = len(names) if names else 1
            
        print(f"Extracted Authors: {ext_authors}")
        
        latex_content = fill_template(metadata, template_type="springer")
        
        a1 = re.findall(r'\\IEEEauthorblockN\{', latex_content)
        a2 = re.findall(r'\\author\{', latex_content)
        a3 = re.findall(r'\\author\*?\[', latex_content)
        
        print(f"\\IEEEauthorblockN: {len(a1)}")
        print(f"\\author{{: {len(a2)}")
        print(f"\\author*[: {len(a3)}")
        print(f"Total Generated: {len(a1) + len(a2) + len(a3)}")
        
        # print the exact author lines to see what they are
        lines = latex_content.split('\n')
        for i, line in enumerate(lines):
            if '\\author' in line or '\\IEEE' in line:
                print(f"L{i}: {line}")

asyncio.run(main())
