import asyncio
from app.db import SessionLocal
from app.models.project import Project
from app.services.template_filler import fill_template

async def run():
    with SessionLocal() as db:
        project = db.query(Project).order_by(Project.created_at.desc()).first()
        try:
            print("Project ID:", project.id)
            sections = project.sections_json
            latex = fill_template(sections, "ieee", [])
            print("Length of latex:", len(latex))
        except Exception as e:
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(run())
