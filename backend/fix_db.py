import asyncio
from app.db import async_session_factory
from app.models import GeneratedLatex, Project
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from app.services.template_filler import fill_template
from app.latex.compiler import LatexCompiler
from app.journal_templates.ieee import IEEE_CONFIG

async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = result.scalars().first()
        
        result2 = await db.execute(select(Project).where(Project.id == project.id).options(selectinload(Project.images)))
        project_full = result2.scalar_one_or_none()
        image_names = [img.original_filename for img in project_full.images] if project_full.images else []
        
        latex_content = fill_template(
            classified=project_full.sections_json,
            template_type="ieee",
            image_filenames=image_names,
            custom_template_code=None,
        )
        
        # Save it to the DB so the user can just compile
        gen_latex = GeneratedLatex(
            project_id=project_full.id,
            latex_content=latex_content,
            compilation_status="pending",
        )
        db.add(gen_latex)
        await db.commit()
        
        print("Generated new latex and saved to DB.")
        
        # Compile it to test
        image_files = [img.file_path for img in project_full.images] if project_full.images else []
        compiler = LatexCompiler()
        res = compiler.compile(latex_content, image_files=image_files)
        
        print("Success:", res["success"])
        if not res["success"]:
            for e in res["errors"]:
                print(e)

asyncio.run(main())
