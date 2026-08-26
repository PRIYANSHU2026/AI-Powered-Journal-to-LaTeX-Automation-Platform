import asyncio
from app.core.db import SessionLocal
from app.models.project import Project, GeneratedLaTeX
from sqlalchemy import select

async def run():
    async with SessionLocal() as db:
        result = await db.execute(select(GeneratedLaTeX).order_by(GeneratedLaTeX.created_at.desc()).limit(1))
        latex = result.scalar_one_or_none()
        if latex:
            print("Length of latex_content:", len(latex.latex_content))
            import re
            print("Sections:", len(re.findall(r'\\section\*?\{', latex.latex_content)))
            print("Figures:", len(re.findall(r'\\begin\{figure\*?\}', latex.latex_content)))
        else:
            print("No latex found")

if __name__ == "__main__":
    asyncio.run(run())
