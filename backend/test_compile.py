import asyncio
from app.db import async_session_factory
from sqlalchemy import select
from app.models.user import User
from app.api.v1.latex import compile_latex, CompileRequest
from app.services.project_service import project_service

async def main():
    async with async_session_factory() as db:
        user = (await db.execute(select(User))).scalars().first()
        req = CompileRequest(
            project_id="59ea97d2-1bcb-4eab-81a6-0a99887c4c26",
            latex_content="""\\documentclass{article}
\\begin{document}
Hello World!
\\end{document}"""
        )
        res = await compile_latex(req, user, db)
        print("Success:", res.success)
        print("PDF Path:", res.pdf_path)
        print("Errors:", res.errors)

asyncio.run(main())
