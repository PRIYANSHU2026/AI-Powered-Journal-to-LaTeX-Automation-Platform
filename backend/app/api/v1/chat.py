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


def _build_document_context(project, latex_source: str | None = None) -> str:
    """Build a condensed document context string from the project data."""
    parts = []

    # Title & basic info
    parts.append(f"Project: {project.title or 'Untitled'}")

    # Sections JSON
    sections_json = project.sections_json
    if sections_json and isinstance(sections_json, dict):
        sections = sections_json.get("sections", [])
        if sections:
            parts.append(f"\n--- DOCUMENT STRUCTURE ({len(sections)} sections) ---")
            for sec in sections:
                sec_type = sec.get("type", "unknown")
                heading = sec.get("heading", sec_type)
                content = sec.get("content", "")
                # Truncate long sections to keep context manageable
                preview = content[:500] + "..." if len(content) > 500 else content
                parts.append(f"\n[{sec_type.upper()}] {heading}:\n{preview}")

    # Current LaTeX source (truncated)
    if latex_source:
        truncated = latex_source[:3000] + "..." if len(latex_source) > 3000 else latex_source
        parts.append(f"\n--- CURRENT LATEX SOURCE (truncated) ---\n{truncated}")

    return "\n".join(parts)


def _get_system_prompt(mode: str, selected_text: str | None, active_section: str | None) -> str:
    """Build the system prompt based on the chat mode."""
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
        "edit": (
            "The user wants to modify specific content in their paper. "
            "Return ONLY the improved text content. "
            "DO NOT generate LaTeX structural commands (no \\documentclass, \\begin{document}, \\section). "
            "Use formal IEEE academic writing style. "
            "Preserve all technical information. Do not invent data."
        ),
        "generate": (
            "Generate new content for the paper as requested. "
            "Return the content as plain text that can be inserted into the paper. "
            "For tables, return LaTeX tabular code. "
            "For equations, return LaTeX math code. "
            "For algorithms, return LaTeX algorithmic code. "
            "Keep everything else as plain text."
        ),
        "fix": (
            "The user needs help fixing LaTeX compilation errors. "
            "Analyze the error and provide the corrected LaTeX code. "
            "Return ONLY the fixed code, no explanations unless asked."
        ),
        "explain": (
            "Explain the requested part of the paper clearly. "
            "Break down equations, methodologies, or results in simple terms."
        ),
    }

    prompt = base + mode_instructions.get(mode, mode_instructions["chat"])

    if selected_text:
        prompt += f"\n\nThe user has selected this text:\n\"\"\"\n{selected_text}\n\"\"\""

    if active_section:
        prompt += f"\n\nThe user is currently working on the '{active_section}' section."

    prompt += (
        "\n\nCRITICAL REQUIREMENT: For EVERY response that modifies the paper, you MUST return a valid JSON patch exactly in this format. DO NOT append content blindly. Do not wrap in markdown blocks, just raw JSON:\n"
        '{\n'
        '  "operation": "replace",\n'
        '  "target": "section_name or selected_text",\n'
        '  "old": "the exact text you are removing",\n'
        '  "new": "the exact new text you are inserting",\n'
        '  "reason": "brief explanation"\n'
        '}\n\n'
        "If you are just answering a question, respond normally in plain text. "
        "But if you want the user to apply a change, you MUST output ONLY the JSON object. "
        "Do not loop or repeat yourself. Keep responses under 1000 tokens."
    )

    return prompt


@router.post("/message")
async def chat_message(
    data: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Handle a chat message with full document context, streaming the response."""
    from app.ai.ollama_provider import OllamaProvider

    provider = OllamaProvider()

    # Check Ollama availability
    if not await provider.is_available():
        return {"error": "Ollama is not running. Please start Ollama to use the AI assistant."}

    # Load project for context
    project = await project_service.get_project(db, data.project_id, current_user.id)
    doc_context = _build_document_context(project, data.latex_source)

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
                max_tokens=4096,
                model_name=data.model_name,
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
