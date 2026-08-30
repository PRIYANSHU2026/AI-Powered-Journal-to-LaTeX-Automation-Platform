"""AI Chat Assistant endpoint — a bounded agentic tool-use loop (investigate
before acting, propose changes, self-verify) rather than a single-shot
"one context blob -> one LLM call" mechanism. See app/ai/agent_loop.py for
the loop itself and app/ai/document_context.py for the context-building
helpers this orchestrator wires together.
"""

import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent_loop import MAX_STEPS_LIGHTWEIGHT, MAX_STEPS_REASONING, run_agent_loop
from app.ai.document_context import (
    _build_document_context,
    _build_scoped_context,
    _find_relevant_sections,
    _resolve_template_code,
    _try_build_missing_section_patch,
    detect_environment,
)
from app.api.deps import get_current_user, get_db
from app.latex.verify import stage_and_verify
from app.models.user import User
from app.services.project_service import project_service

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
    # Frontend-computed fallback for when there's no selected_text to derive
    # this from server-side (e.g. the cursor merely sits inside an
    # environment with nothing selected). Overridden below whenever the
    # backend can compute it directly from selected_text's real position.
    active_environment: str | None = None
    latex_source: str | None = None
    template_type: str | None = None
    custom_template_code: str | None = None
    # True for a right-click "Explain/Edit/Improve/Fix/Generate Selection"
    # action — the request must be answered using ONLY the selected text and
    # its immediate surroundings, never the whole document, and any edit it
    # produces must never touch content outside that selection.
    strict_scope: bool = False


# The editor's default placeholder — see LatexEditorPage.jsx's initial
# `latexContent` state. If this marker is present the user hasn't run Fill
# Template / AI Generate yet, so the "LaTeX source" isn't real content at
# all — asking a model to quote verbatim from it just invites fabrication.
_PLACEHOLDER_MARKER = "Welcome to AutoLaTeX Editor"


def _looks_ungenerated(latex_source: str | None) -> bool:
    """True when there's no real generated LaTeX to ground an edit on."""
    return not latex_source or not latex_source.strip() or _PLACEHOLDER_MARKER in latex_source


# Marks the end of the agent's "thinking/acting" trace and the start of its
# final answer (+ any proposals) in the plain-text stream.
_SENTINEL = "---AGENT-RESULT---"


def _clean_history_content(content: str) -> str:
    """Prior assistant turns must never be fed back as if a proposal in them
    were real, applied document content — it may have been rejected, or
    failed to apply. Keep only the summary text (never a JSON proposal) for
    a sentinel-delimited agent response; fall back to the legacy bare-JSON
    check for older single-shot-shaped messages already in a conversation.
    """
    if _SENTINEL in content:
        after = content.split(_SENTINEL, 1)[1]
        idx = after.find("{")
        return (after[:idx] if idx != -1 else after).strip()
    return "" if content.strip().startswith("{") else content


def _get_system_prompt(
    mode: str, selected_text: str | None, active_section: str | None,
    strict_scope: bool = False, active_environment: str | None = None,
) -> str:
    """Base system prompt per mode. The agent-protocol tool-call contract
    (exactly one JSON action per turn) is appended separately by
    agent_loop._agent_protocol_addendum — this function only sets the
    mode's framing/intent, not the response format.
    """
    base = (
        "You are an expert IEEE research paper co-author and LaTeX assistant. "
        "You have full awareness of the user's research paper including its structure, "
        "sections, figures, tables, equations, and references.\n\n"
    )

    mode_instructions = {
        "chat": (
            "Answer questions about the paper. Provide helpful analysis, "
            "suggestions, and explanations. Be concise and academic."
        ),
        "explain": (
            "Explain the requested part of the paper clearly. "
            "Break down equations, methodologies, or results in simple terms."
        ),
        "generate": (
            "Generate new content for the paper as requested — a table, a new section, "
            "an equation, an algorithm, etc. Use propose_insert to place it; do not describe "
            "it in prose instead of proposing it."
        ),
        "edit": (
            "The user wants to modify content that already exists in the document, or to add "
            "a section that's missing from it entirely. Use read_section/search_latex to see "
            "the REAL, current wording before proposing an edit — never invent generic-sounding "
            "placeholder text of your own, and never guess at an anchor without having actually "
            "seen it (the current document is the ONLY source of truth for what it currently "
            "contains — an earlier turn in this conversation may have been rejected or failed "
            "to apply, never treat your own prior suggestion as real content). Use formal IEEE "
            "academic writing style. Preserve all technical information — do not invent data."
        ),
        "fix": (
            "The user needs help fixing a LaTeX compilation error. Use search_latex to find the "
            "broken portion's exact current text, then propose a targeted, minimal fix for just "
            "that portion — never the whole section or document."
        ),
    }

    prompt = base + mode_instructions.get(mode, mode_instructions["chat"])

    if selected_text:
        prompt += f"\n\nThe user has selected this exact text to work on:\n\"\"\"\n{selected_text}\n\"\"\""

    if strict_scope and selected_text:
        prompt += (
            "\n\nSTRICT SCOPE: this was triggered by right-clicking the SELECTED TEXT above. "
            "You may ONLY reference and modify that selection — nothing else in the document. "
            "Do not discuss, rewrite, or reference surrounding content unless the user's "
            "instruction explicitly asks you to extend beyond the selection."
        )

    if active_section:
        prompt += f"\n\nThe user is currently working on the '{active_section}' section."

    if active_environment:
        prompt += (
            f"\n\nThe relevant text is inside a '{active_environment}' LaTeX environment — preserve "
            "its structure (e.g. table/figure/equation layout) unless explicitly asked to change it. "
            "Never replace it with a different kind of content (like plain prose) just because "
            "that's more familiar."
        )

    return prompt


# Patch-style modes need short, bounded output per step (an action, not a
# document) — capping max_tokens lower for them also shortens the worst
# case if a model still loops despite the repetition breaker in the provider.
_MAX_TOKENS_BY_MODE = {"edit": 1200, "fix": 1200, "generate": 2048, "chat": 2048, "explain": 2048}


@router.post("/message")
async def chat_message(
    data: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Handle a chat message by running the bounded agent loop, streaming
    progress trace lines, then the final answer and any proposed edits."""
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
    #
    # Skipped for strict_scope requests: this shortcut operates on the WHOLE
    # document (it can edit the abstract even if the user selected text in
    # Methodology), which would violate "never touch content outside the
    # selected boundary" if the user's free-text instruction happens to
    # mention a front-matter keyword like "abstract" in passing.
    if not data.strict_scope and data.mode in ("edit", "fix", "generate") and data.latex_source and relevant:
        deterministic_patch = _try_build_missing_section_patch(relevant, data.latex_source, template_code)
        if deterministic_patch:
            async def patch_response():
                yield json.dumps(deterministic_patch)
            return StreamingResponse(patch_response(), media_type="text/plain")

    from app.ai.ollama_provider import OllamaProvider
    from app.ai.model_router import model_router

    # Model-capability tiering — the general chat flow's context sizing is
    # unchanged regardless of model for the doc_context itself, but a ~1B
    # model gets a much smaller step budget (MAX_STEPS_LIGHTWEIGHT) so it
    # never has to sustain a long multi-step protocol it can't reliably
    # follow; a reasoning-capable model gets the full multi-step loop.
    model_profile = model_router.detect_profile(data.model_name or "")
    is_lightweight = not model_profile.reasoning_capable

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

    # Prefer a backend-computed environment (authoritative — derived from the
    # selection's real position in the real current LaTeX) over whatever the
    # frontend supplied; fall back to the frontend's value only when there's
    # no selected_text to compute an offset from at all (e.g. cursor-only,
    # nothing selected).
    active_environment = data.active_environment
    if data.selected_text and data.latex_source:
        idx = data.latex_source.find(data.selected_text)
        if idx != -1:
            computed_env = detect_environment(data.latex_source, idx)
            if computed_env:
                active_environment = computed_env

    if data.strict_scope:
        # Scoped right-click action: small, task-specific context — never
        # the whole-document outline/relevant-section dump the general chat
        # flow sends.
        doc_context = _build_scoped_context(
            project, data.selected_text, data.latex_source, template_code, is_lightweight,
            environment=active_environment,
        )
    else:
        doc_context = _build_document_context(project, data.latex_source, data.message, template_code)

    system_prompt = _get_system_prompt(data.mode, data.selected_text, data.active_section, data.strict_scope, active_environment)

    # Build conversation history block. A scoped action on a lightweight
    # model skips it entirely — it's a single-shot, focused task, and prior
    # turns are just extra context weight a ~1B model can't afford.
    include_history = not (data.strict_scope and is_lightweight)
    conversation_lines = []
    if include_history:
        # Prevent loop repetition by tightly bounding history. A prior
        # assistant turn's proposal is never fed back verbatim (see
        # _clean_history_content) — it may never have been applied
        # (rejected, or failed to parse), so re-feeding it back as
        # conversation context makes the model treat its own earlier guess
        # as if it were the current document state.
        for msg in data.history[-4:]:
            if msg.role == "assistant":
                content = _clean_history_content(msg.content)
                if not content:
                    continue
            else:
                content = msg.content
            role_label = "User" if msg.role == "user" else "Assistant"
            conversation_lines.append(f"{role_label}: {content}\n")
    conversation_block = "CONVERSATION:\n" + "".join(conversation_lines) + f"User: {data.message}"

    max_tokens = _MAX_TOKENS_BY_MODE.get(data.mode, 2048)
    if data.strict_scope and is_lightweight:
        max_tokens = min(max_tokens, 600)  # a scoped edit on a small selection needs far less

    if data.strict_scope:
        # A tiny prompt genuinely needs a tiny context window — this is what
        # actually reduces Ollama's memory/compute footprint on low-end
        # hardware, not just trimming the prompt text.
        num_ctx = 2048 if is_lightweight else 16384
    else:
        num_ctx = 12288

    max_steps = MAX_STEPS_LIGHTWEIGHT if is_lightweight else MAX_STEPS_REASONING

    async def stream_response():
        try:
            proposals: list[dict] = []
            async for event in run_agent_loop(
                provider=provider,
                model_name=data.model_name,
                mode=data.mode,
                system_prompt=system_prompt,
                doc_context=doc_context,
                conversation_block=conversation_block,
                latex_source=data.latex_source,
                sections=all_sections,
                strict_scope=data.strict_scope,
                selected_text=data.selected_text,
                max_steps=max_steps,
                max_tokens=max_tokens,
                num_ctx=num_ctx,
            ):
                if event.kind == "trace":
                    yield event.text + "\n"
                else:  # "final"
                    yield f"\n\n{_SENTINEL}\n" + event.summary
                    proposals = event.proposals
                    if proposals:
                        verify = await stage_and_verify(data.latex_source or "", proposals, project, db)
                        for p in proposals:
                            p["verify"] = verify
                            yield "\n" + json.dumps(p)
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
