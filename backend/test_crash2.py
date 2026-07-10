import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select
from app.db import Base
from app.models.project import Project
from app.models.user import User
from app.core.security import create_access_token
from app.core.config import settings
import requests
from datetime import timedelta

async def main():
    # connect using sqlite async driver
    engine = create_async_engine("sqlite+aiosqlite:///autolatex.db")
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    async with async_session() as db:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = result.scalars().first()
        if not project:
            print("No project found.")
            return
            
        print(f"Project ID: {project.id}")
        user_id = project.owner_id
        
        result = await db.execute(select(User).filter(User.id == user_id))
        user = result.scalars().first()
        
        if not user:
            print("No user found for project.")
            return
            
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        token = create_access_token(
            data={"sub": str(user.id)}, expires_delta=access_token_expires
        )
        
        # 3. Call compile
        print("Calling compile...")
        res = requests.post("http://localhost:8000/api/v1/latex/compile", 
            headers={"Authorization": f"Bearer {token}"},
            json={"project_id": project.id, "latex_content": "\\documentclass{article}\\begin{document}Test\\end{document}"}
        )
        print(res.status_code)
        print(res.text)

asyncio.run(main())
