import requests
import asyncio
from app.db import async_session_factory
from app.models.user import User
from sqlalchemy import select
from app.core.security import create_access_token

async def main():
    try:
        async with async_session_factory() as db:
            user = (await db.execute(select(User))).scalars().first()
            token = create_access_token({"sub": user.id})
            url = "http://localhost:8000/api/v1/projects/59ea97d2-1bcb-4eab-81a6-0a99887c4c26"
            headers = {"Authorization": f"Bearer {token}"}
            res = requests.get(url, headers=headers)
            with open("test_out.txt", "w") as f:
                f.write(f"Keys: {res.json().keys()}\n")
                f.write(f"Documents length: {len(res.json().get('documents', []))}\n")
                # write first doc filename
                docs = res.json().get('documents', [])
                if docs:
                    f.write(f"Doc file type: {docs[0]['file_type']}\n")
    except Exception as e:
        print("EXCEPTION:", e)

asyncio.run(main())
