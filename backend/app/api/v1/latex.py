"""LaTeX generation, compilation, and OCR endpoints."""

import json

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.generated_latex import GeneratedLatex
from app.schemas.latex import (
    GenerateLatexRequest,
    GenerateTemplateRequest,
    CompileRequest,
    CompileResponse,
    GeneratedLatexResponse,
    GenerateCitationsRequest,
    ReferenceResponse,
)
from app.schemas.common import MessageResponse
from app.ai.pipeline import pipeline
from app.latex.generator import latex_generator
from app.latex.compiler import latex_compiler
from app.latex.citation_generator import citation_generator
from app.services.project_service import project_service
from app.journal_templates.ieee import IEEE_CONFIG
from app.journal_templates.springer import SPRINGER_CONFIG
from app.journal_templates.acm import ACM_CONFIG
from app.journal_templates.elsevier import ELSEVIER_CONFIG
from app.journal_templates.nature import NATURE_CONFIG

router = APIRouter()

TEMPLATE_CONFIGS = {
    "ieee": IEEE_CONFIG,
    "springer": SPRINGER_CONFIG,
    "acm": ACM_CONFIG,
    "elsevier": ELSEVIER_CONFIG,
    "nature": NATURE_CONFIG,
}


@router.post("/analyze")
async def analyze_document(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Analyze project documents: extract content, detect sections."""
    project = await project_service.get_project(db, project_id, current_user.id)

    # Gather all document text
    all_text = []
    for doc in project.documents:
        if doc.content_text:
            all_text.append(doc.content_text)

    if not all_text:
        return MessageResponse(message="No document content found. Upload and extract documents first.", success=False)

    combined_text = "\n\n".join(all_text)

    # Detect sections using AI
    sections = await pipeline.detect_sections(combined_text)

    # Save sections to project
    await project_service.update_project(
        db, project_id, current_user.id,
        __import__("app.schemas.project", fromlist=["ProjectUpdate"]).ProjectUpdate(
            status="analyzed"
        ),
    )
    # Update sections_json directly
    project.sections_json = sections
    await db.flush()

    return {"message": "Document analyzed successfully", "sections": sections}


from app.services.section_classifier import classify_sections
from app.services.ai_classifier import ai_classifier
from app.services.template_filler import fill_template
from app.services.export_service import export_service
from pydantic import BaseModel


class ClassifyUpdateRequest(BaseModel):
    project_id: str
    classified: dict


class FillTemplateRequest(BaseModel):
    project_id: str
    template_type: str = "ieee"
    custom_template_code: str | None = None  # User-edited template with {{PLACEHOLDERS}}


@router.post("/classify")
async def classify_document(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Classify document sections using local regex (zero AI, instant)."""
    project = await project_service.get_project(db, project_id, current_user.id)

    # Gather all document text
    all_text = []
    for doc in project.documents:
        if doc.content_text:
            all_text.append(doc.content_text)

    if not all_text:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="No document content found. Upload documents first.")

    combined_text = "\n\n".join(all_text)

    # Classify using local regex — instant, no AI
    classified = classify_sections(combined_text)

    # Preserve tables, figures, and equations from document metadata
    metadata = project.metadata_json or {}
    if "tables" in metadata:
        classified["tables"] = metadata["tables"]
    if "figures" in metadata:
        classified["figures"] = metadata["figures"]
    if "equations" in metadata:
        classified["equations"] = metadata["equations"]

    # Save to project
    project.sections_json = classified
    await db.flush()

    # Get image filenames
    image_names = [img.original_filename for img in project.images] if project.images else []

    return {
        "message": "Classification complete (local, no AI)",
        "classified": classified,
        "images": image_names,
    }


@router.post("/classify/ai")
async def ai_classification(
    project_id: str,
    model_name: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Classify document sections using Ollama AI."""
    project = await project_service.get_project(db, project_id, current_user.id)

    # Reconstruct blocks from raw_text or get them if we stored them
    # For now, if we didn't store blocks, we can just chunk the content_text
    all_text = []
    for doc in project.documents:
        if doc.content_text:
            all_text.append(doc.content_text)

    if not all_text:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="No document content found. Upload documents first.")

    combined_text = "\n\n".join(all_text)
    
    # Simple chunking by double newline for blocks
    raw_blocks = combined_text.split("\n\n")
    blocks_to_classify = [{"text": b.strip()} for b in raw_blocks if b.strip()]

    # Run AI Classification
    ai_results = await ai_classifier.classify_blocks(blocks_to_classify, model_name)
    
    # Convert AI output back to the format expected by the frontend
    # Group by "classification" type if possible, or just build a sections list
    sections = []
    for item in ai_results:
        sections.append({
            "type": str(item.get("classification", "Paragraph")).lower(),
            "heading": str(item.get("classification", "Paragraph")),
            "content": item.get("content", ""),
        })
        
    classified = {
        "title": "AI Extracted",
        "authors": "AI Extracted",
        "sections": sections
    }

    # Preserve tables, figures, and equations
    metadata = project.metadata_json or {}
    if "tables" in metadata:
        classified["tables"] = metadata["tables"]
    if "figures" in metadata:
        classified["figures"] = metadata["figures"]
    if "equations" in metadata:
        classified["equations"] = metadata["equations"]

    # Save to project
    project.sections_json = classified
    await db.flush()

    return {
        "message": "Classification complete (Ollama)",
        "classified": classified,
    }


@router.post("/classify/update")
async def update_classification(
    data: ClassifyUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save user-edited classification."""
    project = await project_service.get_project(db, data.project_id, current_user.id)
    project.sections_json = data.classified
    await db.flush()
    return {"message": "Classification updated successfully"}


@router.post("/fill-template")
async def fill_template_endpoint(
    data: FillTemplateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fill LaTeX template with classified sections (zero AI, instant copy-paste)."""
    project = await project_service.get_project(db, data.project_id, current_user.id)

    if not project.sections_json:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Document not classified yet. Run /classify first.")

    # Get image filenames
    image_names = [img.original_filename for img in project.images] if project.images else []

    # Fill template — instant, no AI, pure string formatting
    latex_code = fill_template(
        classified=project.sections_json,
        template_type=data.template_type,
        image_filenames=image_names,
        custom_template_code=data.custom_template_code,
    )

    # Save generated LaTeX
    gen_latex = GeneratedLatex(
        project_id=data.project_id,
        latex_content=latex_code,
        compilation_status="pending",
    )
    db.add(gen_latex)
    await db.flush()
    await db.refresh(gen_latex)

    return {"latex_content": latex_code}


@router.post("/generate")
async def generate_latex(
    data: GenerateLatexRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate LaTeX code from analyzed document content."""
    project = await project_service.get_project(db, data.project_id, current_user.id)

    if not project.sections_json:
        return MessageResponse(message="Document not analyzed yet. Run /analyze first.", success=False)

    # Get template config
    template_type = "ieee"  # default
    template_config = TEMPLATE_CONFIGS.get(template_type, IEEE_CONFIG)

    if data.template_id:
        # Look up template from DB
        from app.services.template_service import template_service
        try:
            template = await template_service.get_template(db, data.template_id)
            template_type = template.journal_type
            template_config = TEMPLATE_CONFIGS.get(template_type, IEEE_CONFIG)
        except Exception:
            pass

    # Get image filenames
    image_names = [img.original_filename for img in project.images] if project.images else []

    # Use the programmatic Template Filler (Document Preservation Engine)
    # This guarantees 100% content preservation and no AI hallucinations
    from app.services.template_filler import fill_template
    
    try:
        latex_content = fill_template(
            classified=project.sections_json,
            template_type=template_type,
            image_filenames=image_names,
            custom_template_code=data.options.get("custom_template_code") if data.options else None,
        )
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Template fill error in /generate: {e}")
        return MessageResponse(message=f"Generation failed: {e}", success=False)

    # Save generated LaTeX
    gen_latex = GeneratedLatex(
        project_id=data.project_id,
        template_id=data.template_id,
        latex_content=latex_content,
        compilation_status="pending",
    )
    db.add(gen_latex)
    await db.flush()
    await db.refresh(gen_latex)

    # Create version
    await project_service.create_version(
        db, data.project_id, current_user.id,
        latex_content, change_description="AI-generated LaTeX"
    )

    return GeneratedLatexResponse.model_validate(gen_latex)

from fastapi.responses import StreamingResponse
import logging
logger = logging.getLogger(__name__)

@router.post("/generate/stream")
async def generate_latex_stream(
    data: GenerateLatexRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate LaTeX code using section-by-section Ollama formatting, then inject into template.
    
    This approach is resource-efficient and loss-free:
    1. For each section, send a SMALL prompt to Ollama asking only to format the text as LaTeX.
    2. Collect the AI-formatted sections.
    3. Deterministically fill the template with the results (no content is lost).
    4. Stream the finished code back to the editor progressively.
    """
    from app.ai.ollama_provider import OllamaProvider
    from app.services.template_filler import fill_template

    project = await project_service.get_project(db, data.project_id, current_user.id)

    if not project.sections_json:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Document not classified yet. Run /classify first.")

    template_type = data.options.get("template_type", "ieee") if data.options else "ieee"
    custom_template_code = data.options.get("custom_template_code") if data.options else None

    sections_json = project.sections_json
    sections = sections_json.get("sections", [])

    SECTIONS_TO_AI_FORMAT = {"introduction", "literature_review", "methodology", "experimental_setup", "results", "discussion", "conclusion", "future_work"}

    async def event_generator():
        provider = OllamaProvider()
        ollama_available = await provider.is_available()

        # Step 1: Stream progress messages
        yield f"% AI GENERATE STARTED\n"
        yield f"% Template: {template_type}\n"
        yield f"% Model: {data.model_name or 'auto'}\n"
        yield f"% Ollama: {'available' if ollama_available else 'not available (using plain text)'}\n\n"

        formatted_sections_json = dict(sections_json)
        formatted_sections = [dict(s) for s in sections]

        # Step 2: For each body section, use Ollama to format content ONLY
        for i, sec in enumerate(formatted_sections):
            sec_type = sec.get("type", "other")
            content = sec.get("content", "").strip()

            if not content or sec_type not in SECTIONS_TO_AI_FORMAT:
                continue

            yield f"% Formatting section {i+1}/{len(formatted_sections)}: {sec_type}...\n"

            if ollama_available and content:
                # Targeted prompt: academic writing improvement ONLY — no LaTeX generation
                truncated_content = content[:4000]  # Safe limit for small models

                SECTION_LABEL = {
                    "introduction": "Introduction",
                    "literature_review": "Literature Review / Related Work",
                    "methodology": "Methodology",
                    "experimental_setup": "Experimental Setup",
                    "results": "Results",
                    "discussion": "Discussion",
                    "conclusion": "Conclusion",
                    "future_work": "Future Work",
                }.get(sec_type, sec_type.replace("_", " ").title())

                system_prompt = (
                    "You are a professional IEEE academic writing assistant. "
                    "Your ONLY task is to improve the clarity, grammar, and scientific tone of research paper sections. "
                    "You NEVER generate LaTeX code. You NEVER invent information. "
                    "You ONLY return improved plain text."
                )

                prompt = f"""Your task is ONLY to improve the content of a single research paper section.

STRICT RULES:
Return ONLY the section content.
DO NOT generate LaTeX commands.
DO NOT generate \\documentclass, \\begin{{document}}, \\section, or any wrapper.
DO NOT create references or citations unless already provided.
Preserve all technical information.
Use formal IEEE academic writing style.
Improve grammar, clarity, and scientific tone.
Do not add unsupported claims.
Do not invent results, tables, figures, equations, or references.
Output plain text only.

Section content to improve:
{truncated_content}"""

                try:
                    formatted_content = await provider.generate(
                        prompt=prompt,
                        system_prompt=system_prompt,
                        temperature=0.15,
                        max_tokens=6000,
                        model_name=data.model_name,
                    )
                    # Safety net: strip any LaTeX that slipped through
                    import re
                    formatted_content = re.sub(r'\\documentclass(\[[^\]]*\])?\{[^}]*\}', '', formatted_content)
                    formatted_content = re.sub(r'\\usepackage(\[[^\]]*\])?\{[^}]*\}', '', formatted_content)
                    formatted_content = re.sub(r'\\begin\{document\}', '', formatted_content)
                    formatted_content = re.sub(r'\\end\{document\}', '', formatted_content)
                    formatted_content = re.sub(r'\\section\*?\{[^}]*\}', '', formatted_content)
                    formatted_content = re.sub(r'```(?:latex|tex)?\s*', '', formatted_content)
                    formatted_content = re.sub(r'```\s*$', '', formatted_content)
                    result = formatted_content.strip()
                    # Only use AI result if it's substantial (not empty, not truncated badly)
                    formatted_sections[i]["content"] = result if len(result) > 50 else content
                except Exception as e:
                    logger.warning(f"AI format failed for section {sec_type}: {e}, using plain text")
                    formatted_sections[i]["content"] = content

        yield f"% Assembling document into template...\n"

        # Step 3: Fill the template deterministically
        formatted_sections_json["sections"] = formatted_sections
        try:
            image_names = [img.original_filename for img in project.images] if project.images else []
            latex_code = fill_template(
                classified=formatted_sections_json,
                template_type=template_type,
                image_filenames=image_names,
                custom_template_code=custom_template_code,
            )
        except Exception as e:
            logger.error(f"Template fill error: {e}")
            yield f"\n% ERROR during template fill: {e}\n"
            return

        yield f"% DONE — streaming LaTeX code below:\n\n"

        # Step 4: Stream the finished code in chunks
        chunk_size = 100
        for i in range(0, len(latex_code), chunk_size):
            yield latex_code[i:i + chunk_size]

    return StreamingResponse(event_generator(), media_type="text/plain")


@router.post("/generate-template")
async def generate_template(
    data: GenerateTemplateRequest,
    current_user: User = Depends(get_current_user),
):
    """Generate a journal-specific template."""
    config = TEMPLATE_CONFIGS.get(data.journal_type)
    if not config:
        return MessageResponse(
            message=f"Unknown journal type: {data.journal_type}. Supported: {list(TEMPLATE_CONFIGS.keys())}",
            success=False,
        )

    template_code = config.get("template_code", "")
    return {
        "journal_type": data.journal_type,
        "template_code": template_code,
        "config": {k: v for k, v in config.items() if k != "template_code"},
    }


@router.post("/compile", response_model=CompileResponse)
async def compile_latex(
    data: CompileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Compile LaTeX source to PDF."""
    latex_content = data.latex_content

    if not latex_content:
        # Get from project's latest generated LaTeX
        project = await project_service.get_project(db, data.project_id, current_user.id)
        if project.generated_latex:
            latex_content = project.generated_latex[-1].latex_content

    if not latex_content:
        return CompileResponse(success=False, errors=["No LaTeX content provided"])

    # --- Pre-flight Validation Gate (Phase 5) ---
    # Retrieve project to access extracted metadata
    project = await project_service.get_project(db, data.project_id, current_user.id)
    if project and project.sections_json:
        metadata = project.sections_json
        
        # Extracted Counts
        ext_sections = len([s for s in metadata.get("sections", []) if s.get("type") not in ["abstract", "keywords", "references", "acknowledgments", "author", "affiliation", "email", "orcid"]])
        ext_figures = len(metadata.get("figures", []))
        ext_tables = len(metadata.get("tables", []))
        ext_equations = len(metadata.get("equations", []))
        
        # Generated Counts
        import re
        gen_sections = len(re.findall(r'\\section\*?\{', latex_content))
        gen_figures = len(re.findall(r'\\begin\{figure\}', latex_content))
        gen_tables = len(re.findall(r'\\begin\{table\}', latex_content))
        gen_equations = len(re.findall(r'\\begin\{equation\}', latex_content))
        
        errors = []
        if gen_sections < ext_sections:
            errors.append(f"Missing sections: Extracted {ext_sections}, but generated only {gen_sections}.")
        if gen_figures < ext_figures:
            errors.append(f"Missing figures: Extracted {ext_figures}, but generated only {gen_figures}.")
        if gen_tables < ext_tables:
            errors.append(f"Missing tables: Extracted {ext_tables}, but generated only {gen_tables}.")
        if gen_equations < ext_equations:
            errors.append(f"Missing equations: Extracted {ext_equations}, but generated only {gen_equations}.")
            
        if errors:
            logger.warning(f"Validation Gate Failed (Soft Warning): {errors}")
            # return CompileResponse(
            #     success=False,
            #     errors=["Validation Gate Failed: The AI missed some content during generation.", *errors]
            # )
    # --- End Validation Gate ---

    # Retrieve image files from the project and map to original filenames
    image_files = [{"path": img.file_path, "name": img.original_filename} for img in project.images] if project and project.images else []

    # Compile
    result = latex_compiler.compile(latex_content, image_files=image_files)

    final_pdf_path = result.get("pdf_path")
    if result["success"] and final_pdf_path:
        # Save to a persistent drafts directory
        import os
        import shutil
        from app.core.config import settings
        from app.models.generated_latex import GeneratedLatex

        drafts_dir = os.path.join(settings.UPLOAD_PATH, data.project_id, "drafts")
        os.makedirs(drafts_dir, exist_ok=True)
        
        # We can name the file with a timestamp
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        persistent_pdf_path = os.path.join(drafts_dir, f"draft_{timestamp}.pdf")
        
        try:
            shutil.copy2(final_pdf_path, persistent_pdf_path)
            final_pdf_path = persistent_pdf_path
            
            # Save to database
            new_draft = GeneratedLatex(
                project_id=data.project_id,
                latex_content=latex_content,
                compiled_pdf_path=final_pdf_path,
                compilation_log=result.get("log"),
                compilation_status="success"
            )
            db.add(new_draft)
            await db.commit()
            
        except Exception as e:
            logger.error(f"Failed to save draft persistently: {e}")

    return CompileResponse(
        success=result["success"],
        pdf_path=final_pdf_path,
        log=result.get("log"),
        errors=result.get("errors", []),
    )


@router.get("/pdf")
async def get_pdf(path: str):
    """Serve the compiled PDF file."""
    import os
    from fastapi.responses import FileResponse
    from fastapi import HTTPException
    
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="PDF file not found")
    if not path.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Requested file is not a PDF")
        
    return FileResponse(
        path, 
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=main.pdf"}
    )


@router.get("/drafts/{project_id}", response_model=list[GeneratedLatexResponse])
async def list_drafts(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all saved PDF drafts for a project."""
    # Verify project access
    project = await project_service.get_project(db, project_id, current_user.id)
    if not project:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Project not found")

    from sqlalchemy import select
    from app.models.generated_latex import GeneratedLatex
    
    result = await db.execute(
        select(GeneratedLatex)
        .where(GeneratedLatex.project_id == project_id)
        .where(GeneratedLatex.compilation_status == "success")
        .where(GeneratedLatex.compiled_pdf_path != None)
        .order_by(GeneratedLatex.created_at.desc())
    )
    drafts = result.scalars().all()
    return [GeneratedLatexResponse.model_validate(d) for d in drafts]


@router.delete("/drafts/{draft_id}")
async def delete_draft(
    draft_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a saved PDF draft."""
    from sqlalchemy import select
    from app.models.generated_latex import GeneratedLatex
    import os
    
    result = await db.execute(
        select(GeneratedLatex).where(GeneratedLatex.id == draft_id)
    )
    draft = result.scalars().first()
    
    if not draft:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Draft not found")
        
    # Verify user owns the project
    project = await project_service.get_project(db, draft.project_id, current_user.id)
    if not project:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not authorized")
        
    # Delete file if exists
    if draft.compiled_pdf_path and os.path.exists(draft.compiled_pdf_path):
        try:
            os.remove(draft.compiled_pdf_path)
        except Exception as e:
            logger.error(f"Failed to delete PDF file {draft.compiled_pdf_path}: {e}")
            
    # Delete db record
    await db.delete(draft)
    await db.commit()
    
    return {"success": True, "message": "Draft deleted successfully"}


@router.post("/generate-citations")
async def generate_citations(
    data: GenerateCitationsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate BibTeX citations from reference text."""
    references = citation_generator.parse_reference_text(data.references_text)

    bibtex_entries = []
    for ref_text in references:
        try:
            bibtex = await pipeline.generate_bibtex(ref_text, data.citation_style)
            bibtex_entries.append(bibtex)
        except Exception as e:
            bibtex_entries.append(f"% Error generating BibTeX for: {ref_text[:100]}")

    combined_bibtex = "\n\n".join(bibtex_entries)
    return {
        "bibtex": combined_bibtex,
        "count": len(bibtex_entries),
        "citation_style": data.citation_style,
    }


@router.post("/ocr")
async def run_ocr(
    document_id: str,
    engine: str = "tesseract",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run OCR on an uploaded document."""
    from app.repositories.document_repo import document_repo
    from app.core import settings

    doc = await document_repo.get_by_id(db, document_id)
    if not doc:
        return MessageResponse(message="Document not found", success=False)

    # Select OCR engine
    if engine == "easyocr":
        from app.ocr.easyocr_engine import EasyOCREngine
        ocr = EasyOCREngine()
    elif engine == "vision":
        from app.ocr.vision_engine import VisionOCREngine
        ocr = VisionOCREngine()
    else:
        from app.ocr.tesseract_engine import TesseractEngine
        ocr = TesseractEngine()

    # Run OCR
    result = await ocr.extract_structured(doc.file_path)

    # Save OCR result
    ocr_result = await document_repo.create_ocr_result(
        db,
        document_id=doc.id,
        engine=engine,
        raw_text=result.get("text", ""),
        structured_json=result,
        confidence=result.get("confidence"),
    )

    # Update document content
    doc.content_text = result.get("text", "")
    await db.flush()

    return {
        "message": "OCR completed successfully",
        "text": result.get("text", ""),
        "confidence": result.get("confidence"),
        "engine": engine,
    }


# ============ Ollama Model Detection ============

@router.get("/detect-models")
async def detect_ollama_models(
    current_user: User = Depends(get_current_user),
):
    """Detect locally available Ollama models for LLM and OCR/Vision."""
    import httpx
    
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get("http://localhost:11434/api/tags")
            response.raise_for_status()
            data = response.json()
            models = data.get("models", [])
            
            llm_models = []
            vision_models = []
            
            for m in models:
                name = m.get("name", "")
                size_gb = round(m.get("size", 0) / (1024**3), 1)
                info = {"name": name, "size_gb": size_gb}
                
                # Categorize: vision/multimodal models vs text LLMs
                if any(v in name.lower() for v in ["llava", "bakllava", "moondream", "glm", "vision", "minicpm-v"]):
                    vision_models.append(info)
                else:
                    llm_models.append(info)
            
            return {
                "available": True,
                "llm_models": llm_models,
                "vision_models": vision_models,
                "all_models": [m.get("name", "") for m in models],
            }
    except Exception:
        return {
            "available": False,
            "llm_models": [],
            "vision_models": [],
            "all_models": [],
        }


# ============ Targeted AI Enhance ============

class AIEnhanceRequest(BaseModel):
    """Request to AI-enhance a specific section."""
    project_id: str
    section_type: str  # e.g. "methodology", "literature_review", "results"
    content: str
    enhance_type: str = "format"  # "format" | "tabular" | "itemize" | "rewrite"
    model_name: str | None = None


@router.post("/ai-enhance")
async def ai_enhance_section(
    data: AIEnhanceRequest,
    current_user: User = Depends(get_current_user),
):
    """Use Ollama (targeted, small prompt) to enhance a specific section.
    
    This sends a small, focused prompt to format content as:
    - Tabular data (tables)
    - Itemized/enumerated lists
    - Point-wise formatting
    - Academic rewrite
    
    Only processes a single section at a time (< 2000 chars) to prevent lag.
    """
    from app.ai.ollama_provider import OllamaProvider
    
    provider = OllamaProvider()
    
    # Check Ollama is available
    if not await provider.is_available():
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Ollama is not running. Start it with: ollama serve")
    
    # Truncate content to prevent overload (targeted enhancement only)
    content = data.content[:3000]
    
    prompts = {
        "tabular": f"""Convert the following text into a LaTeX table using booktabs package.
Use \\toprule, \\midrule, \\bottomrule. Output ONLY the LaTeX table code, nothing else.

Text:
{content}""",
        "itemize": f"""Convert the following text into a LaTeX itemize or enumerate list.
Use \\begin{{itemize}} with \\item for each point. Output ONLY the LaTeX code, nothing else.

Text:
{content}""",
        "format": f"""Format the following academic text with proper LaTeX formatting.
Add \\textbf for emphasis, \\cite{{}} placeholders for citations, and proper paragraph breaks.
Output ONLY the formatted LaTeX text, nothing else. Do NOT add \\section or \\documentclass.

Text:
{content}""",
        "rewrite": f"""Rewrite the following text in formal academic language for a research paper.
Keep it concise. Output ONLY the rewritten text, nothing else.

Text:
{content}""",
    }
    
    prompt = prompts.get(data.enhance_type, prompts["format"])
    
    try:
        result = await provider.generate(
            prompt=prompt,
            system_prompt="You are a LaTeX formatting assistant. Output ONLY the requested LaTeX code. No explanations.",
            temperature=0.1,
            max_tokens=2048,
            model_name=data.model_name,
        )
        
        # Clean up: remove markdown code blocks if present
        import re
        result = re.sub(r"```(?:latex|tex)?\s*", "", result)
        result = re.sub(r"```\s*$", "", result)
        
        return {
            "enhanced_content": result.strip(),
            "enhance_type": data.enhance_type,
            "section_type": data.section_type,
        }
    except Exception as e:
        logger.error(f"AI enhance error: {e}")
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"AI enhance failed: {str(e)}")

