"""Self-verification for the AI agent loop — stage proposed edits against a
copy of the document and compile-check them before the human ever sees the
diff. Fails open on any error/timeout/missing compiler: never blocks the
chat response, since this is a bonus safety net, not a required gate (the
human always reviews the actual diff regardless of verify status).
"""

import asyncio
import logging
import os
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.anchor import find_edit_anchor
from app.latex.compiler import latex_compiler

logger = logging.getLogger(__name__)

# Deliberately tighter than the compiler's own worst case (tectonic can
# retry up to 4x at 120s = ~8min worst case) — fail open with "skipped"
# rather than block the chat response for that long.
VERIFY_TIMEOUT_SECONDS = 45


async def resolve_compile_assets(project, latex_content: str, db: AsyncSession) -> tuple[list[dict], str | None]:
    """Resolve image_files/template_dir for a compile — the exact logic
    already used by the /compile endpoint (app/api/v1/latex.py), extracted
    here so both call sites share one implementation instead of drifting.
    `project.images` is already eager-loaded wherever `project` came from
    project_service.get_project(), so this costs zero extra queries for the
    common (non-custom-template) case.
    """
    image_files = (
        [{"path": img.file_path, "name": img.original_filename} for img in project.images]
        if project and project.images else []
    )

    template_dir = None
    is_custom_template = False
    if project and project.template_id:
        try:
            uuid.UUID(str(project.template_id))
            is_custom_template = True
        except ValueError:
            pass

    if is_custom_template:
        from app.models.template import Template
        from sqlalchemy.future import select
        stmt = select(Template).where(Template.id == project.template_id)
        res = await db.execute(stmt)
        tmpl = res.scalar_one_or_none()
        if tmpl and tmpl.file_path:
            template_dir = tmpl.file_path
    else:
        template_type = "ieee"
        if "sn-jnl" in latex_content:
            template_type = "springer"
        elif "acmart" in latex_content:
            template_type = "acm"
        elif "elsarticle" in latex_content:
            template_type = "elsevier"

        if template_type == "springer":
            springer_assets = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../journal_templates/assets/springer")
            if os.path.exists(springer_assets):
                template_dir = springer_assets

    return image_files, template_dir


def _apply_proposal(text: str, proposal: dict) -> tuple[str, bool]:
    """Apply one proposal to `text` using the same anchor matcher the agent
    loop already validated it against. Returns (new_text, applied)."""
    if proposal.get("operation") == "replace":
        anchor = find_edit_anchor(text, proposal.get("old", ""))
        if not anchor:
            return text, False
        return text[:anchor["start"]] + proposal.get("new", "") + text[anchor["end"]:], True

    if proposal.get("operation") == "insert":
        anchor = find_edit_anchor(text, proposal.get("anchor", ""))
        if not anchor:
            return text, False
        pos = anchor["end"] if proposal.get("position", "after") == "after" else anchor["start"]
        content = proposal.get("content", "")
        return text[:pos] + "\n" + content + "\n" + text[pos:], True

    return text, False


async def stage_and_verify(latex_source: str, proposals: list[dict], project, db: AsyncSession) -> dict:
    """Apply all proposals sequentially to a COPY of latex_source, then
    compile the staged result. Never raises — always returns a status dict.
    """
    if not proposals or not latex_source:
        return {"status": "skipped", "detail": "Nothing to verify."}

    staged = latex_source
    unresolved = 0
    for p in proposals:
        staged, applied = _apply_proposal(staged, p)
        if not applied:
            unresolved += 1

    if staged == latex_source:
        return {"status": "skipped", "detail": "Nothing to verify (no proposal could be staged)."}

    try:
        image_files, template_dir = await resolve_compile_assets(project, staged, db)
    except Exception as e:
        logger.warning(f"stage_and_verify: could not resolve compile assets: {e}")
        image_files, template_dir = [], None

    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(latex_compiler.compile, staged, None, None, image_files, template_dir),
            timeout=VERIFY_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        return {"status": "skipped", "detail": "Compile check timed out — skipped."}
    except Exception as e:
        return {"status": "skipped", "detail": f"Compile check unavailable: {e}"}

    log = result.get("log") or ""
    if not result.get("success") and ("compiler command not found" in log or "compiler command not found" in "; ".join(result.get("errors") or [])):
        return {"status": "skipped", "detail": "No LaTeX compiler installed."}

    if result.get("success"):
        note = f" ({unresolved} proposal(s) could not be staged and were skipped.)" if unresolved else ""
        return {"status": "ok", "detail": f"Compiles cleanly.{note}"}

    errors = "; ".join((result.get("errors") or [])[:3]) or "Unknown compile error."
    return {"status": "compile_failed", "detail": errors}
