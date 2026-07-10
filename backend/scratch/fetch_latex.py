import asyncio
import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.future import select
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.models.generated_latex import GeneratedLatex

engine = create_async_engine('sqlite+aiosqlite:///app.db')
async_session = sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

async def main():
    async with async_session() as session:
        result = await session.execute(select(GeneratedLatex).order_by(GeneratedLatex.created_at.desc()).limit(1))
        latex = result.scalar_one_or_none()
        if latex:
            with open('scratch/latest.tex', 'w') as f:
                f.write(latex.latex_content)
            print(f"Saved latest latex to scratch/latest.tex, length: {len(latex.latex_content)}")
        else:
            print("No generated latex found.")

asyncio.run(main())
