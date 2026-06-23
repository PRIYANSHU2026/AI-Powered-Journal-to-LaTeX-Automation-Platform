import asyncio
import os
import shutil
from app.db import async_session_factory
from app.models import GeneratedLatex, Project
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from app.services.template_filler import fill_template
from app.latex.compiler import LatexCompiler

async def main():
    async with async_session_factory() as db:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = result.scalars().first()
        
        result2 = await db.execute(select(Project).where(Project.id == project.id).options(selectinload(Project.images)))
        project_full = result2.scalar_one_or_none()
        
        # Get existing generated latex record
        result3 = await db.execute(select(GeneratedLatex).where(GeneratedLatex.project_id == project.id).order_by(GeneratedLatex.created_at.desc()).limit(1))
        gen_latex = result3.scalars().first()
        
        image_names = [img.original_filename for img in project_full.images] if project_full.images else []
        
        latex_content = fill_template(
            classified=project_full.sections_json,
            template_type="ieee",
            image_filenames=image_names,
            custom_template_code=None,
        )
        
        image_files = [{"path": img.file_path, "name": img.original_filename} for img in project_full.images] if project_full.images else []
        compiler = LatexCompiler()
        res = compiler.compile(latex_content, image_files=image_files)
        
        if res["success"]:
            # Copy PDF to static/exports
            pdf_filename = f"{project.id}_compiled.pdf"
            pdf_path = os.path.join("static", "exports", pdf_filename)
            os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
            shutil.copy2(res["pdf_path"], pdf_path)
            
            if gen_latex:
                gen_latex.compiled_pdf_path = pdf_path
                gen_latex.compilation_status = "success"
                gen_latex.latex_content = latex_content
                gen_latex.compilation_log = res["log"]
                await db.commit()
                print("Successfully updated database and PDF!")
        else:
            print("Still failing:", res["errors"])

asyncio.run(main())
