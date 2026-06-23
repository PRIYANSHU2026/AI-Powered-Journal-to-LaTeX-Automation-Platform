"""Quality Validation Layer for Research Manuscripts.

Validates that all essential components are present before generating LaTeX.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.services.project_service import project_service

logger = logging.getLogger(__name__)

router = APIRouter()

@router.get("/{project_id}")
async def validate_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Run a pre-flight validation check on the project data."""
    project = await project_service.get_project(db, project_id, current_user.id)
    
    report = {
        "score": 100,
        "checks": [],
        "warnings": [],
        "errors": []
    }
    
    sections = project.sections_json or {}
    metadata = project.metadata_json or {}
    
    # Check 1: Title and Authors
    has_title = bool(sections.get("title")) and sections.get("title") != "Untitled"
    has_authors = bool(sections.get("authors"))
    
    if has_title:
        report["checks"].append({"item": "Title", "status": "pass"})
    else:
        report["checks"].append({"item": "Title", "status": "error"})
        report["errors"].append("Missing paper title.")
        report["score"] -= 10
        
    if has_authors:
        report["checks"].append({"item": "Authors", "status": "pass"})
    else:
        report["checks"].append({"item": "Authors", "status": "error"})
        report["errors"].append("Missing author block.")
        report["score"] -= 15

    # Check 2: Abstract
    section_list = sections.get("sections", [])
    has_abstract = any(s.get("type") == "abstract" for s in section_list)
    if has_abstract:
        report["checks"].append({"item": "Abstract", "status": "pass"})
    else:
        report["checks"].append({"item": "Abstract", "status": "error"})
        report["errors"].append("Missing abstract section.")
        report["score"] -= 10

    # Check 3: References
    has_references = any(s.get("type") == "references" for s in section_list)
    if has_references:
        report["checks"].append({"item": "References", "status": "pass"})
    else:
        report["checks"].append({"item": "References", "status": "error"})
        report["errors"].append("Missing references bibliography.")
        report["score"] -= 10
        
    # Check 4: Equations
    equations = metadata.get("equations", [])
    if equations:
        report["checks"].append({"item": "Equations", "status": "pass", "details": f"{len(equations)} detected"})
    else:
        report["checks"].append({"item": "Equations", "status": "warning", "details": "None detected"})
        report["warnings"].append("No equations detected in the document.")
        report["score"] -= 2

    # Check 5: Figures
    figures = metadata.get("figures", [])
    if figures:
        report["checks"].append({"item": "Figures", "status": "pass", "details": f"{len(figures)} detected"})
    else:
        report["checks"].append({"item": "Figures", "status": "warning", "details": "None detected"})
        report["warnings"].append("No figures detected.")
        report["score"] -= 2
        
    # Check 6: Tables
    tables = metadata.get("tables", [])
    if tables:
        report["checks"].append({"item": "Tables", "status": "pass", "details": f"{len(tables)} detected"})
    else:
        report["checks"].append({"item": "Tables", "status": "warning", "details": "None detected"})
        report["warnings"].append("No tables detected.")
        report["score"] -= 2
        
    # Ensure score doesn't drop below 0
    report["score"] = max(0, report["score"])
    
    return {
        "status": "success",
        "readiness_score": report["score"],
        "report": report
    }
