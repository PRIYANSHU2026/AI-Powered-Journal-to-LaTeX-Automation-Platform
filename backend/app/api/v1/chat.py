"""AI Chat Assistant endpoint — Cursor/Copilot style contextual editing."""

import json
import logging
import re

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.services.project_service import project_service
from app.services.template_filler import _escape_latex, _strip_float_environments, _strip_latex_wrappers

logger = logging.getLogger(__name__)

router = APIRouter()


class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    project_id: str
    message: str
    history: list[ChatMessage] = []
    model_name: str | None = None
    mode: str = "chat"  # "chat" | "edit" | "generate" | "fix" | "explain"
    selected_text: str | None = None
    active_section: str | None = None
    latex_source: str | None = None
    template_type: str | None = None
    custom_template_code: str | None = None


# The editor's default placeholder — see LatexEditorPage.jsx's initial
# `latexContent` state. If this marker is present the user hasn't run Fill
# Template / AI Generate yet, so the "LaTeX source" isn't real content at
# all — asking a model to quote verbatim from it just invites fabrication.
_PLACEHOLDER_MARKER = "Welcome to AutoLaTeX Editor"


def _looks_ungenerated(latex_source: str | None) -> bool:
    """True when there's no real generated LaTeX to ground an edit on."""
    return not latex_source or not latex_source.strip() or _PLACEHOLDER_MARKER in latex_source


def _find_relevant_sections(sections: list[dict], message: str, max_sections: int = 2, max_chars: int = 2500) -> list[dict]:
    """Find sections whose heading/type is referenced by the user's message.

    The outline alone (heading + length) isn't enough to ground an edit —
    the model needs the REAL current content, and that lives in the
    classified sections from Review Classification, not just the compiled
    LaTeX (which may be stale, unfilled, or worded differently). Matching by
    keyword keeps this cheap and avoids re-sending the whole document.
    """
    msg_lower = message.lower()
    matches = []
    for sec in sections:
        heading = (sec.get("heading") or "").lower()
        sec_type = (sec.get("type") or "").lower()
        needles = {w for w in (heading.split() + sec_type.replace("_", " ").split()) if len(w) > 3}
        if needles and any(n in msg_lower for n in needles):
            trimmed = dict(sec)
            content = (sec.get("content", "") or "")
            if len(content) > max_chars:
                trimmed["content"] = content[:max_chars] + "\n[... truncated ...]"
            matches.append(trimmed)
    return matches[:max_sections]


# ─── Template Knowledge Graph ────────────────────────────────────────────
#
# Both built-in and custom templates share the same {{PLACEHOLDER}} scheme
# (see template_filler.py) — {{ABSTRACT}}/{{KEYWORDS}} are always wrapped in
# whatever LaTeX environment the template's author put around them (e.g.
# \begin{abstract}...\end{abstract} for IEEE, \keywords{...} for ACM). That
# makes the template's own raw code a "knowledge graph" we can read
# structural facts out of directly, instead of hardcoding per-template
# special cases or hoping a local model infers the right wrapper from
# scratch — which is exactly where it kept getting the abstract wrong.

_FRONT_MATTER_PLACEHOLDER = {"abstract": "{{ABSTRACT}}", "keywords": "{{KEYWORDS}}"}

# Content this trivial isn't worth preserving — it's either genuinely empty
# or one of the app's own placeholder stubs, so filling it in counts as
# "adding the missing section" rather than "overwriting the user's work".
_STUB_MARKERS = ("your abstract goes here", "welcome to autolatex")


def _resolve_template_code(template_type: str | None, custom_template_code: str | None) -> str | None:
    """Get the raw template code currently in effect for this project."""
    if custom_template_code and custom_template_code.strip():
        return custom_template_code
    if template_type:
        from app.api.v1.latex import TEMPLATE_CONFIGS
        config = TEMPLATE_CONFIGS.get(template_type)
        if config:
            return config.get("template_code")
    return None


def _extract_wrapper_from_template(template_code: str, placeholder: str) -> tuple[str, str] | None:
    """Find the LaTeX environment immediately wrapping a {{PLACEHOLDER}} in
    the template's raw code, e.g. "\\begin{abstract}\\n{{ABSTRACT}}\\n\\end{abstract}"
    -> ("\\begin{abstract}", "\\end{abstract}"). Returns None if the
    placeholder isn't wrapped in a \\begin/\\end environment (e.g. a bare
    \\keywords{{{KEYWORDS}}} command, or the placeholder is absent).
    """
    idx = template_code.find(placeholder)
    if idx == -1:
        return None
    before, after = template_code[:idx], template_code[idx + len(placeholder):]
    begin_matches = list(re.finditer(r'\\begin\{([^}]+)\}', before))
    if not begin_matches:
        return None
    env = begin_matches[-1].group(1)
    end_marker = f"\\end{{{env}}}"
    if end_marker not in after:
        return None
    return begin_matches[-1].group(0), end_marker


def _summarize_template_structure(template_code: str | None) -> str:
    """Render a compact structural summary of the active template — which
    environment/command wraps each part — so the model has explicit
    placement guidance instead of guessing at LaTeX conventions."""
    if not template_code:
        return ""
    lines = []
    for sec_type, placeholder in _FRONT_MATTER_PLACEHOLDER.items():
        wrapper = _extract_wrapper_from_template(template_code, placeholder)
        if wrapper:
            lines.append(f"- {sec_type}: wrapped in {wrapper[0]} ... {wrapper[1]}, right after \\maketitle")
        elif placeholder in template_code:
            lines.append(f"- {sec_type}: inserted directly at {placeholder} (no surrounding environment)")
    if "{{BODY}}" in template_code:
        lines.append("- Body sections: plain \\section{...} / \\subsection{...} commands")
    ref_wrapper = _extract_wrapper_from_template(template_code, "{{REFERENCES}}")
    if ref_wrapper:
        lines.append(f"- References: wrapped in {ref_wrapper[0]} ... {ref_wrapper[1]}, each as \\bibitem{{}} entries")
    if not lines:
        return ""
    return "\n--- TEMPLATE STRUCTURE (Knowledge Graph) ---\n" + "\n".join(lines)


def _is_stub_content(text: str) -> bool:
    stripped = (text or "").strip()
    if len(stripped) < 15:
        return True
    return any(marker in stripped.lower() for marker in _STUB_MARKERS)


def _try_build_missing_section_patch(relevant_sections: list[dict], latex_source: str, template_code: str | None) -> dict | None:
    """If the user's message is about a front-matter section (abstract,
    keywords) that Review Classification has real content for, but the
    current LaTeX either never got that section filled in or only has an
    empty/placeholder stub — build the exact insert/replace patch to fix it,
    using the template's own wrapper syntax. This is deterministic (no LLM
    involved) specifically because getting the LaTeX wrapper right is where
    local models keep failing on this exact case.

    Returns None if nothing here applies (section already has real content,
    template structure unknown, etc.) — the caller should fall back to the
    normal LLM-driven edit flow.
    """
    if not latex_source or not template_code:
        return None

    for sec in relevant_sections:
        sec_type = (sec.get("type") or "").lower()
        placeholder = _FRONT_MATTER_PLACEHOLDER.get(sec_type)
        if not placeholder:
            continue
        content = (sec.get("content") or "").strip()
        if not content:
            continue  # nothing real in Review Classification to insert either

        wrapper = _extract_wrapper_from_template(template_code, placeholder)
        if not wrapper:
            continue
        begin_marker, end_marker = wrapper
        safe_content = _escape_latex(_strip_float_environments(_strip_latex_wrappers(content)))

        block_re = re.compile(re.escape(begin_marker) + r'(.*?)' + re.escape(end_marker), re.DOTALL)
        m = block_re.search(latex_source)
        if m:
            if not _is_stub_content(m.group(1)):
                continue  # already has real content — this isn't a "missing" case
            return {
                "operation": "replace",
                "old": m.group(0),
                "new": f"{begin_marker}\n{safe_content}\n{end_marker}",
                "reason": f"Filled the empty {sec_type} using the real content from Review Classification.",
            }

        anchor_m = re.search(r'\\maketitle', latex_source) or re.search(r'\\begin\{document\}', latex_source)
        if not anchor_m:
            continue
        anchor_text = anchor_m.group(0)
        return {
            "operation": "replace",
            "old": anchor_text,
            "new": f"{anchor_text}\n\n{begin_marker}\n{safe_content}\n{end_marker}",
            "reason": f"Added the missing {sec_type}, using the real content from Review Classification.",
        }

    return None


def _build_document_context(project, latex_source: str | None = None, message: str = "", template_code: str | None = None) -> str:
    """Build a condensed document context string from the project data.

    Kept deliberately compact. The previous version sent a 500-char content
    preview for EVERY section (up to 69 on a real document from this
    project) plus a 3000-char LaTeX slice — easily overflowing an 8K-token
    context window, which is what caused the model to degenerate into
    repeating itself. Sections now get a one-line outline entry, and the
    freed-up budget goes to the LaTeX source instead — that's the actual
    ground truth text the model must quote verbatim to produce a valid
    "old" anchor for an edit, and 3000 chars regularly cut off before
    reaching whatever section the user actually asked about.
    """
    parts = []

    parts.append(f"Project: {project.title or 'Untitled'}")

    sections_json = project.sections_json
    sections = []
    if sections_json and isinstance(sections_json, dict):
        sections = sections_json.get("sections", [])
        if sections:
            parts.append(f"\n--- DOCUMENT OUTLINE ({len(sections)} sections) ---")
            for sec in sections:
                sec_type = sec.get("type", "unknown")
                heading = sec.get("heading", sec_type) or sec_type
                length = len(sec.get("content", "") or "")
                parts.append(f"- [{sec_type}] {heading} ({length} chars)")

    # Ground the model on the REAL, current text from Review Classification
    # for whichever section(s) the user's message is actually about — the
    # outline above only gives headings, not content, and the compiled
    # LaTeX below may be stale or not yet generated at all.
    relevant = _find_relevant_sections(sections, message) if message else []
    if relevant:
        parts.append("\n--- RELEVANT SECTION CONTENT (real, current text from Review Classification) ---")
        for sec in relevant:
            content = (sec.get("content", "") or "").strip()
            parts.append(f"\n[{sec.get('type', '')}] {sec.get('heading', '')}:\n{content or '(empty)'}")

    if latex_source:
        LATEX_BUDGET = 10000
        if len(latex_source) > LATEX_BUDGET:
            truncated = (
                latex_source[:LATEX_BUDGET]
                + f"\n% ... [{len(latex_source) - LATEX_BUDGET} more characters omitted — "
                "ask the user to select the relevant text if it's not shown here] ..."
            )
        else:
            truncated = latex_source
        parts.append(f"\n--- CURRENT LATEX SOURCE ---\n{truncated}")

    template_structure = _summarize_template_structure(template_code)
    if template_structure:
        parts.append(template_structure)

    return "\n".join(parts)


def _get_system_prompt(mode: str, selected_text: str | None, active_section: str | None) -> str:
    """Build the system prompt based on the chat mode.

    "edit"/"fix" (modifying existing text) and "chat"/"explain"/"generate"
    (answering, or adding brand-new text) need different response contracts.
    Forcing every mode through the same "output JSON unless just answering a
    question" instruction made local models inconsistent about which one
    applied, and they'd sometimes dump a full plain-text rewrite of a
    section instead of a patch — which the frontend would then insert
    alongside the untouched original, looking like the whole document got
    rewritten and duplicated.
    """
    base = (
        "You are an expert IEEE research paper co-author and LaTeX assistant. "
        "You have full awareness of the user's research paper including its structure, "
        "sections, figures, tables, equations, and references.\n\n"
    )

    mode_instructions = {
        "chat": (
            "Answer questions about the paper. Provide helpful analysis, "
            "suggestions, and explanations. Be concise and academic. "
            "Respond in plain text — do not output JSON."
        ),
        "explain": (
            "Explain the requested part of the paper clearly. "
            "Break down equations, methodologies, or results in simple terms. "
            "Respond in plain text — do not output JSON."
        ),
        "generate": (
            "Generate new content for the paper as requested. "
            "Return ONLY the new content as plain text/LaTeX that can be inserted where the "
            "user is working — no JSON wrapper, no explanation, no markdown code fences. "
            "For tables, return LaTeX tabular code. For equations, return LaTeX math code. "
            "For algorithms, return LaTeX algorithmic code."
        ),
        "edit": (
            "The user wants to modify content that already exists in the 'CURRENT LATEX "
            "SOURCE' below, or to add a section that's missing from it entirely. Use the real "
            "wording shown under 'RELEVANT SECTION CONTENT' (from Review Classification) as "
            "your source of truth for what the paper actually says — never invent "
            "generic-sounding placeholder text of your own. If a 'TEMPLATE STRUCTURE (Knowledge "
            "Graph)' block is present, it tells you exactly which LaTeX environment/command wraps "
            "each part of this specific template (e.g. abstract, keywords) — use it to place a "
            "new or missing section correctly instead of guessing at LaTeX conventions. Use "
            "formal IEEE academic writing style. Preserve all technical information — do not "
            "invent data. You must return a targeted, minimal patch, never a rewrite of the "
            "whole section or document (see the JSON format below)."
        ),
        "fix": (
            "The user needs help fixing a LaTeX compilation error. Analyze the error against "
            "the 'CURRENT LATEX SOURCE' below (and the 'TEMPLATE STRUCTURE' block, if present, "
            "for the correct environment/command syntax this template expects) and return a "
            "targeted, minimal patch for just the broken portion — never the whole section or "
            "document (see the JSON format below)."
        ),
    }

    prompt = base + mode_instructions.get(mode, mode_instructions["chat"])

    if selected_text:
        prompt += f"\n\nThe user has selected this exact text to work on:\n\"\"\"\n{selected_text}\n\"\"\""

    if active_section:
        prompt += f"\n\nThe user is currently working on the '{active_section}' section."

    if mode in ("edit", "fix"):
        prompt += (
            "\n\nRespond with ONLY a raw JSON object — no markdown fences, no text before or "
            "after it — in exactly this shape:\n"
            '{\n'
            '  "operation": "replace",\n'
            '  "old": "<a short excerpt copied character-for-character from the CURRENT LATEX SOURCE above that anchors the edit>",\n'
            '  "new": "<only the replacement for that excerpt>",\n'
            '  "reason": "<brief explanation>"\n'
            '}\n\n'
            "Rules:\n"
            '- "old" must match the CURRENT LATEX SOURCE EXACTLY — copy it verbatim, including '
            "spacing and LaTeX commands. Do not paraphrase or reconstruct it from memory.\n"
            '- Keep "old" as short as possible while still uniquely identifying the spot — a '
            "sentence or a few lines. Never the entire section or document.\n"
            "- If the text to edit isn't visible in the CURRENT LATEX SOURCE provided (it may "
            "have been truncated), say so in plain text instead of guessing at an anchor.\n"
            "- Never repeat yourself or loop."
        )

    return prompt


# Patch-style modes need short, bounded output (a snippet, not a document) —
# capping max_tokens lower for them also shortens the worst case if a model
# still loops despite the repetition breaker in the provider.
_MAX_TOKENS_BY_MODE = {"edit": 1200, "fix": 1200, "generate": 2048, "chat": 2048, "explain": 2048}


@router.post("/message")
async def chat_message(
    data: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Handle a chat message with full document context, streaming the response."""
    # Load project for context
    project = await project_service.get_project(db, data.project_id, current_user.id)

    sections_json = project.sections_json
    all_sections = sections_json.get("sections", []) if isinstance(sections_json, dict) else []
    relevant = _find_relevant_sections(all_sections, data.message) if data.message else []
    template_code = _resolve_template_code(data.template_type, data.custom_template_code)

    # Deterministic shortcut: if the message is about a front-matter section
    # (abstract, keywords) that Review Classification has real content for,
    # and it's missing or still an empty/placeholder stub in the LaTeX, fix
    # it directly using the template's own wrapper syntax — no LLM involved.
    # This is exactly the case that kept failing ("model fail to miss
    # abstract"): getting \begin{abstract}...\end{abstract} placement right
    # is a template-structure fact, not something worth leaving to a local
    # model's judgment. It also works without Ollama running at all.
    if data.mode in ("edit", "fix", "generate") and data.latex_source and relevant:
        deterministic_patch = _try_build_missing_section_patch(relevant, data.latex_source, template_code)
        if deterministic_patch:
            async def patch_response():
                yield json.dumps(deterministic_patch)
            return StreamingResponse(patch_response(), media_type="text/plain")

    from app.ai.ollama_provider import OllamaProvider

    provider = OllamaProvider()

    # Check Ollama availability
    if not await provider.is_available():
        return {"error": "Ollama is not running. Please start Ollama to use the AI assistant."}

    # Guard rail for edit/fix: without a real generated LaTeX document or an
    # explicit text selection, there's nothing concrete for the model to
    # anchor a replacement to — left to guess, it fabricates a plausible-
    # looking "old" excerpt instead of quoting the real paper (this is what
    # produced generic, made-up content dressed up as an "edit"). Refuse
    # deterministically instead of letting the model improvise.
    if data.mode in ("edit", "fix") and not data.selected_text and _looks_ungenerated(data.latex_source):
        async def no_content_response():
            yield (
                "There's no generated LaTeX yet for me to edit, so I can't safely point at "
                "existing text to replace. Click **Fill Template** or **AI Generate** first, "
                "or select the exact text you want changed in the editor, then try again."
            )
        return StreamingResponse(no_content_response(), media_type="text/plain")

    doc_context = _build_document_context(project, data.latex_source, data.message, template_code)

    # Build system prompt
    system_prompt = _get_system_prompt(data.mode, data.selected_text, data.active_section)

    # Build conversation messages
    full_prompt_parts = [
        f"DOCUMENT CONTEXT:\n{doc_context}\n\n",
        "CONVERSATION:\n",
    ]
    # Prevent loop repetition by tightly bounding history
    for msg in data.history[-4:]:  
        role_label = "User" if msg.role == "user" else "Assistant"
        full_prompt_parts.append(f"{role_label}: {msg.content}\n")

    full_prompt_parts.append(f"User: {data.message}")
    full_prompt = "".join(full_prompt_parts)

    async def stream_response():
        try:
            async for chunk in provider.generate_stream(
                prompt=full_prompt,
                system_prompt=system_prompt,
                temperature=0.2,
                max_tokens=_MAX_TOKENS_BY_MODE.get(data.mode, 2048),
                model_name=data.model_name,
                num_ctx=12288,
            ):
                yield chunk
        except Exception as e:
            logger.error(f"Chat stream error: {e}")
            yield f"\n\n❌ Error: {str(e)}"

    return StreamingResponse(stream_response(), media_type="text/plain")


@router.get("/models")
async def list_chat_models(current_user: User = Depends(get_current_user)):
    """List available Ollama models for the chat assistant."""
    from app.ai.ollama_provider import OllamaProvider

    provider = OllamaProvider()
    if not await provider.is_available():
        return {"available": False, "models": []}

    models = await provider.list_models()
    return {"available": True, "models": models}
