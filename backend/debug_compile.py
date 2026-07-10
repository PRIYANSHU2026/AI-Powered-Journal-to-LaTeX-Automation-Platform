import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select
from app.db import Base
from app.models.project import Project
from app.core.config import settings

async def main():
    engine = create_async_engine(settings.SQLALCHEMY_DATABASE_URI)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    async with async_session() as db:
        result = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(1))
        project = result.scalars().first()
        
        if not project:
            print("No project found.")
            return
            
        print(f"Project ID: {project.id}")
        
        # Test Validation Logic
        metadata = project.sections_json
        if not metadata:
            print("No sections_json in project.")
            return
            
        print("Running validation logic...")
        try:
            sections = metadata.get("sections") or []
            ext_sections = len([s for s in sections if s.get("type") not in ["abstract", "keywords", "references", "acknowledgments", "author", "affiliation", "email", "orcid"]])
            ext_figures = len(metadata.get("figures") or [])
            ext_tables = len(metadata.get("tables") or [])
            ext_equations = len(metadata.get("equations") or [])
            
            ext_authors = len([s for s in sections if s.get("type", "").lower() == "author"])
            if ext_authors == 0 and metadata.get("authors"):
                import re
                raw_authors = str(metadata.get("authors", ""))
                names = []
                for line in raw_authors.split('\n'):
                    if '@' in line and len(line) < 60:
                        continue
                    if re.search(r'department|university|institute|college|school of', line, re.IGNORECASE):
                        continue
                    cleaned = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\d,\s]+$', '', line).strip()
                    cleaned = re.sub(r'^[\d¹²³⁴⁵⁶⁷⁸⁹⁰\s]+', '', cleaned).strip()
                    if cleaned and len(cleaned) < 50 and not re.search(r'department|email|university', cleaned, re.IGNORECASE):
                        names.append(cleaned)
                ext_authors = len(names) if names else 1
                
            ext_refs = 0
            ref_section = next((s for s in sections if s.get("type", "").lower() == "references"), None)
            if ref_section and ref_section.get("content"):
                from app.agents.reference_agent import reference_agent
                import re
                parsed_refs = reference_agent.process_references(str(ref_section.get("content", "")))
                ext_refs = len(re.findall(r'\\bibitem', parsed_refs))
                
            print(f"Extracted Sections: {ext_sections}")
            print(f"Extracted Figures: {ext_figures}")
            print(f"Extracted Tables: {ext_tables}")
            print(f"Extracted Equations: {ext_equations}")
            print(f"Extracted Authors: {ext_authors}")
            print(f"Extracted References: {ext_refs}")
            print("Logic passed without crashing!")
        except Exception as e:
            import traceback
            traceback.print_exc()

asyncio.run(main())
