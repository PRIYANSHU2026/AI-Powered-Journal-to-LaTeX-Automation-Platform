"""Bounded ReAct-style agent loop that powers the AI chat's edit/fix/generate/
chat/explain modes — replaces the old single-shot "one context blob -> one
LLM call -> at most one JSON patch" mechanism. The model can investigate
(list_sections/read_section/search_latex) before proposing changes
(propose_edit/propose_insert), each validated immediately server-side so a
bad anchor becomes a correctable observation instead of a silently-broken
proposal, then must call finish. Degrades gracefully for lightweight models
via a small MAX_STEPS cap rather than a different code path.
"""

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import AsyncIterator

from app.ai.anchor import find_edit_anchor, find_scoped_edit_anchor
from app.ai.document_context import _section_span_in_latex

logger = logging.getLogger(__name__)


# ─── JSON action extraction/repair (Python port of AIChatPanel.jsx's chain) ──

def extract_first_json_object(text: str) -> str | None:
    """Brace-depth scan (skipping braces inside string literals) that
    recovers the first complete {...} object in `text`, even if the model
    emitted several concatenated ones."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escape_next = False
    for i in range(start, len(text)):
        ch = text[i]
        if escape_next:
            escape_next = False
            continue
        if ch == "\\":
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None  # unterminated


def extract_all_json_objects(text: str) -> list[str]:
    """Repeatedly extract the next complete JSON object after each one
    found — used for the final multi-proposal payload, where several
    objects are genuinely expected back-to-back."""
    objects = []
    offset = 0
    while offset < len(text):
        obj = extract_first_json_object(text[offset:])
        if not obj:
            break
        idx = text.find(obj, offset)
        objects.append(obj)
        offset = idx + len(obj)
    return objects


def repair_json_escapes(text: str) -> str:
    """Double any backslash that is NOT already a valid JSON escape — the
    exact failure mode a local model hits writing LaTeX-heavy JSON (writes
    \\textit without doubling the backslash for JSON)."""
    def repl(m):
        nxt = m.group(1)
        return m.group(0) if nxt in '"\\/bfnrtu' else "\\\\" + nxt
    return re.sub(r'\\(.)', repl, text)


def unescape_stray_control_chars(s: str) -> str:
    """\\t/\\b/\\f/\\r are valid JSON escapes, so repair_json_escapes
    correctly leaves them alone — but they're exactly what a model gets
    when it forgot to double-escape \\textit or \\begin. Restore each to
    the backslash+letter it almost certainly meant. \\n is deliberately
    excluded — a real embedded newline is common and legitimate in LaTeX
    source, too ambiguous to "fix" automatically."""
    letter_for = {"\t": "t", "\b": "b", "\f": "f", "\r": "r"}
    return re.sub(r'[\t\b\f\r]', lambda m: "\\" + letter_for[m.group(0)], s)


def parse_agent_action(raw: str) -> dict | None:
    """Extract and parse the model's ONE JSON tool-call action from its raw
    response, using the same recovery chain proven for edit-mode patches.
    Requires a "tool" key with a string value — anything else (a bare edit
    patch missing "tool", or plain prose) is not-an-action to the caller.
    """
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip()
    if cleaned.startswith("```json"):
        cleaned = re.sub(r'^```json', '', cleaned)
        cleaned = re.sub(r'```$', '', cleaned).strip()
    elif cleaned.startswith("```"):
        cleaned = re.sub(r'^```', '', cleaned)
        cleaned = re.sub(r'```$', '', cleaned).strip()

    candidate = extract_first_json_object(cleaned) or cleaned
    parsed = None
    for attempt in (candidate, repair_json_escapes(candidate)):
        try:
            parsed = json.loads(attempt)
            break
        except (json.JSONDecodeError, ValueError):
            continue
    if not isinstance(parsed, dict) or not isinstance(parsed.get("tool"), str):
        return None

    args = parsed.get("args")
    args = dict(args) if isinstance(args, dict) else {}
    for key, val in list(args.items()):
        if isinstance(val, str):
            args[key] = unescape_stray_control_chars(val)
    return {"tool": parsed["tool"], "args": args}


# ─── Tool set / mode gating ──────────────────────────────────────────────

READ_ONLY_TOOLS = {"list_sections", "read_section", "search_latex", "finish"}
MODE_TOOLS = {
    "chat": READ_ONLY_TOOLS,
    "explain": READ_ONLY_TOOLS,
    "generate": READ_ONLY_TOOLS | {"propose_insert"},
    "edit": READ_ONLY_TOOLS | {"propose_edit", "propose_insert"},
    "fix": READ_ONLY_TOOLS | {"propose_edit", "propose_insert"},
}


def _tools_for_request(mode: str, strict_scope: bool) -> set[str]:
    tools = set(MODE_TOOLS.get(mode, READ_ONLY_TOOLS))
    if strict_scope:
        # A scoped right-click action must stay scoped — letting it read the
        # whole document/outline would weaken the exact boundary guarantee
        # _build_scoped_context already enforces by withholding them.
        tools = tools - {"list_sections", "read_section"}
    return tools | {"finish"}


# ─── Tool implementations ────────────────────────────────────────────────

def _find_section_by_ref(sections: list[dict], section_ref: str) -> dict | None:
    ref_lower = (section_ref or "").strip().lower()
    if not ref_lower:
        return None
    for sec in sections:
        if (sec.get("type") or "").lower() == ref_lower:
            return sec
    for sec in sections:
        if (sec.get("heading") or "").strip().lower() == ref_lower:
            return sec
    for sec in sections:
        heading = (sec.get("heading") or "").lower()
        sec_type = (sec.get("type") or "").lower()
        if ref_lower in heading or ref_lower in sec_type or (heading and heading in ref_lower):
            return sec
    return None


def _tool_list_sections(sections: list[dict]) -> str:
    if not sections:
        return "No classified sections available for this project."
    lines = [
        f"- [{s.get('type', 'unknown')}] {s.get('heading') or s.get('type') or '?'} ({len(s.get('content') or '')} chars)"
        for s in sections
    ]
    return f"Document outline ({len(sections)} sections):\n" + "\n".join(lines)


def _tool_read_section(args: dict, sections: list[dict], latex_source: str | None) -> str:
    section_ref = args.get("section") or args.get("heading") or args.get("type") or ""
    sec = _find_section_by_ref(sections, section_ref)
    if not sec:
        available = ", ".join(filter(None, (s.get("heading") or s.get("type") for s in sections[:15])))
        return f'No section matching "{section_ref}" found. Available: {available or "(none)"}'

    label = sec.get("heading") or sec.get("type") or "?"
    if latex_source:
        span = _section_span_in_latex(latex_source, sec)
        if span:
            start, end = span
            text = latex_source[start:end].strip()
            if len(text) > 3000:
                text = text[:3000] + "\n... [truncated] ..."
            return f'Real, current LaTeX for "{label}":\n{text}'

    content = (sec.get("content") or "").strip()
    if not content:
        return f'Section "{label}" exists but has no content yet.'
    if len(content) > 3000:
        content = content[:3000] + "\n... [truncated] ..."
    return f'Content for "{label}" (from Review Classification — not yet in the compiled LaTeX; do not quote this as an "old" anchor):\n{content}'


def _tool_search_latex(args: dict, search_space: str) -> str:
    query = (args.get("query") or "").strip()
    if not query:
        return 'No query provided — specify a "query" string to search for.'
    if not search_space:
        return "No LaTeX source available to search."

    max_matches, context_radius = 3, 150
    matches = []
    start_idx = 0
    while len(matches) < max_matches:
        idx = search_space.find(query, start_idx)
        if idx == -1:
            break
        ctx_start = max(0, idx - context_radius)
        ctx_end = min(len(search_space), idx + len(query) + context_radius)
        matches.append(search_space[ctx_start:ctx_end])
        start_idx = idx + len(query)

    if matches:
        joined = "\n---\n".join(matches)
        return f'Found {len(matches)} exact match(es) for "{query}" (verbatim — use this exact wording in propose_edit):\n{joined}'

    anchor = find_edit_anchor(search_space, query)
    if anchor:
        ctx_start = max(0, anchor["start"] - context_radius)
        ctx_end = min(len(search_space), anchor["end"] + context_radius)
        label = "a fuzzy near-match (wording differs slightly)" if anchor["fuzzy"] else "a near match (only whitespace differs)"
        return f'No exact match, but found {label}:\n{search_space[ctx_start:ctx_end]}'

    return (
        f'No match found for "{query}" anywhere in the current document. It may not exist, or '
        "your wording differs — try a shorter/simpler substring, or use read_section to see the real current text."
    )


def _validate_latex_snippet(text: str) -> list[str]:
    """Cheap, deterministic LaTeX sanity checks — brace balance and
    \\begin/\\end pairing — run on a proposal's new/content text before it's
    queued, so a structurally broken suggestion becomes a correctable
    observation the model can fix, instead of ever reaching the human."""
    issues = []
    depth = 0
    i = 0
    unexpected_close = False
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text) and text[i + 1] in '{}':
            i += 2
            continue
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth < 0:
                unexpected_close = True
                break
        i += 1
    if unexpected_close:
        issues.append("unbalanced braces (unexpected '}')")
    elif depth > 0:
        issues.append(f"unbalanced braces ({depth} unclosed '{{')")

    begins = re.findall(r'\\begin\{([a-zA-Z*]+)\}', text)
    ends = re.findall(r'\\end\{([a-zA-Z*]+)\}', text)
    if begins or ends:
        from collections import Counter
        bc, ec = Counter(begins), Counter(ends)
        for env in sorted(set(bc) | set(ec)):
            if bc.get(env, 0) != ec.get(env, 0):
                issues.append(f'unbalanced \\begin{{{env}}}/\\end{{{env}}}')
    return issues


def _tool_propose_edit(args: dict, search_space: str, strict_scope: bool, selected_text: str | None) -> tuple[str, dict | None]:
    old = args.get("old")
    new = args.get("new")
    reason = args.get("reason") or ""
    if not isinstance(old, str) or not old.strip():
        return 'propose_edit requires a non-empty "old" string — use search_latex first to find the exact text.', None
    if not isinstance(new, str):
        return 'propose_edit requires a "new" string (can be empty to delete the "old" text).', None

    anchor = find_scoped_edit_anchor(search_space, old, selected_text) if (strict_scope and selected_text) else find_edit_anchor(search_space, old)
    if not anchor:
        scope_note = " within your selection" if strict_scope else ""
        preview = old[:80] + ("..." if len(old) > 80 else "")
        return f'Could not find "{preview}" in the current document{scope_note}. Use search_latex to find the exact current wording before proposing an edit.', None

    issues = _validate_latex_snippet(new)
    if issues:
        return f'The proposed "new" text has LaTeX issues: {"; ".join(issues)}. Fix and try again.', None

    proposal = {"operation": "replace", "old": old, "new": new, "reason": reason}
    confidence = "an approximate (fuzzy) match" if anchor["fuzzy"] else "an exact match"
    return f'✅ Edit queued for review — found {confidence} for "old".', proposal


def _tool_propose_insert(args: dict, search_space: str, strict_scope: bool, selected_text: str | None) -> tuple[str, dict | None]:
    anchor_text = args.get("anchor")
    content = args.get("content")
    position = args.get("position") if args.get("position") in ("before", "after") else "after"
    reason = args.get("reason") or ""

    if not isinstance(content, str) or not content.strip():
        return 'propose_insert requires a non-empty "content" string.', None

    issues = _validate_latex_snippet(content)
    if issues:
        return f'The proposed "content" has LaTeX issues: {"; ".join(issues)}. Fix and try again.', None

    if strict_scope and selected_text and not (isinstance(anchor_text, str) and anchor_text.strip()):
        # Default to the end of the selection — matches the existing scoped
        # generate-insert behavior in LatexEditorPage.jsx.
        proposal = {"operation": "insert", "anchor": selected_text, "position": "after", "content": content, "reason": reason}
        return "✅ Insert queued for review — anchored after your selection.", proposal

    if not isinstance(anchor_text, str) or not anchor_text.strip():
        return (
            'propose_insert requires a non-empty "anchor" string (or, for a brand-new section with '
            r'no natural predecessor, anchor on "\end{document}" with position "before").'
        ), None

    anchor = find_scoped_edit_anchor(search_space, anchor_text, selected_text) if (strict_scope and selected_text) else find_edit_anchor(search_space, anchor_text)
    if not anchor:
        scope_note = " within your selection" if strict_scope else ""
        preview = anchor_text[:80] + ("..." if len(anchor_text) > 80 else "")
        return f'Could not find the anchor "{preview}" in the current document{scope_note}. Use search_latex to find exact wording to anchor on.', None

    proposal = {"operation": "insert", "anchor": anchor_text, "position": position, "content": content, "reason": reason}
    confidence = "an approximate (fuzzy) match" if anchor["fuzzy"] else "an exact match"
    return f"✅ Insert queued for review — found {confidence} for the anchor.", proposal


def _execute_tool(tool: str, args: dict, latex_source: str | None, sections: list[dict],
                   search_space: str, strict_scope: bool, selected_text: str | None) -> tuple[str, dict | None]:
    if tool == "list_sections":
        return _tool_list_sections(sections), None
    if tool == "read_section":
        return _tool_read_section(args, sections, latex_source), None
    if tool == "search_latex":
        return _tool_search_latex(args, search_space), None
    if tool == "propose_edit":
        return _tool_propose_edit(args, search_space, strict_scope, selected_text)
    if tool == "propose_insert":
        return _tool_propose_insert(args, search_space, strict_scope, selected_text)
    return f"Unknown tool: {tool}", None


def _trace_label(tool: str, args: dict) -> str:
    if tool == "list_sections":
        return "📋 Listing document sections..."
    if tool == "read_section":
        return f'📖 Reading "{args.get("section", "?")}" section...'
    if tool == "search_latex":
        return f'🔍 Searching for "{str(args.get("query", ""))[:60]}"...'
    if tool == "propose_edit":
        return "✏️ Preparing an edit..."
    if tool == "propose_insert":
        return "➕ Preparing new content..."
    return f"⚙️ {tool}..."


# ─── System prompt addendum ──────────────────────────────────────────────

_TOOL_DOCS = {
    "list_sections": '{"tool": "list_sections", "args": {}} — get the document\'s section outline.',
    "read_section": '{"tool": "read_section", "args": {"section": "<heading or type>"}} — get a section\'s real, full current content.',
    "search_latex": '{"tool": "search_latex", "args": {"query": "<text to find>"}} — find where text currently appears, verbatim, with context. ALWAYS use this before propose_edit unless you are already 100% certain of the exact current wording and escaping.',
    "propose_edit": '{"tool": "propose_edit", "args": {"old": "<exact excerpt from CURRENT LATEX SOURCE or a search_latex result>", "new": "<replacement>", "reason": "..."}} — validated immediately; a bad "old" returns an error instead of being queued.',
    "propose_insert": '{"tool": "propose_insert", "args": {"anchor": "<exact excerpt>", "position": "before"|"after", "content": "...", "reason": "..."}} — for a brand-new section with no natural predecessor, anchor on "\\end{document}" with position "before".',
    "finish": '{"tool": "finish", "args": {"summary": "<final plain-text answer for the user>"}} — ALWAYS call this last.',
}
_TOOL_ORDER = ("list_sections", "read_section", "search_latex", "propose_edit", "propose_insert", "finish")


def _agent_protocol_addendum(tools_allowed: set[str], strict_scope: bool) -> str:
    lines = [_TOOL_DOCS[t] for t in _TOOL_ORDER if t in tools_allowed]
    scope_note = (
        "\n\nSTRICT SCOPE is active: search_latex/propose_edit/propose_insert only "
        "operate within the user's selected text — nothing else in the document."
        if strict_scope else ""
    )
    return (
        "\n\n--- AGENT PROTOCOL ---\n"
        "You may investigate before answering. Each turn, respond with ONLY ONE raw JSON "
        "object — no markdown fences, no text before or after it:\n\n"
        + "\n".join(f"- {d}" for d in lines) + scope_note +
        "\n\nRules:\n"
        "- EXACTLY ONE JSON object per response, always.\n"
        r'- Every LaTeX backslash inside any string value MUST be a DOUBLED backslash (\\textit not \textit).' "\n"
        "- Don't repeat an action you already took with the same arguments.\n"
        "- Call finish as soon as you have enough information — don't investigate more than necessary.\n"
    )


# ─── Loop ─────────────────────────────────────────────────────────────────

MAX_STEPS_LIGHTWEIGHT = 2
MAX_STEPS_REASONING = 6
_MAX_OBSERVATION_CHARS = 1200
_MAX_SCRATCHPAD_CHARS = 6000


@dataclass
class LoopEvent:
    kind: str  # "trace" | "final"
    text: str = ""
    summary: str = ""
    proposals: list[dict] = field(default_factory=list)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated, {len(text) - limit} more characters] ..."


def _cap_scratchpad(entries: list[str], limit: int) -> list[str]:
    # Drop the oldest entries first — the model needs recent observations
    # most, and this is what keeps worst-case prompt size bounded.
    total = sum(len(e) for e in entries)
    while total > limit and len(entries) > 1:
        removed = entries.pop(0)
        total -= len(removed)
    return entries


def _fallback_summary(proposals: list[dict]) -> str:
    if proposals:
        return f"I've prepared {len(proposals)} change{'s' if len(proposals) != 1 else ''} for your review below."
    return (
        "I ran out of investigation steps without reaching a final answer — try asking again "
        "with a narrower request, or select the specific text you want changed."
    )


async def run_agent_loop(
    *, provider, model_name, mode, system_prompt, doc_context, conversation_block,
    latex_source, sections, strict_scope, selected_text, max_steps, max_tokens, num_ctx,
    temperature=0.2,
) -> AsyncIterator[LoopEvent]:
    tools_allowed = _tools_for_request(mode, strict_scope)
    agent_system_prompt = system_prompt + _agent_protocol_addendum(tools_allowed, strict_scope)
    search_space = selected_text if (strict_scope and selected_text) else (latex_source or "")

    scratchpad: list[str] = []
    proposals: list[dict] = []
    consecutive_parse_failures = 0
    deadline = time.monotonic() + (60 if max_steps <= MAX_STEPS_LIGHTWEIGHT else 150)

    for step in range(max_steps):
        is_last = step == max_steps - 1 or time.monotonic() > deadline
        remaining = max_steps - step
        step_prompt = (
            f"DOCUMENT CONTEXT:\n{doc_context}\n\n"
            f"{conversation_block}"
            + (("\n\nSCRATCHPAD (your own prior actions this turn):\n" + "\n".join(scratchpad)) if scratchpad else "")
            + (
                "\n\nThis is your LAST step — you MUST call finish now with your best answer, "
                "using everything you've already learned."
                if is_last else
                f"\n\nYou have {remaining} step(s) left."
            )
        )

        raw = ""
        try:
            async for chunk in provider.generate_stream(
                prompt=step_prompt, system_prompt=agent_system_prompt, temperature=temperature,
                max_tokens=max_tokens, model_name=model_name, num_ctx=num_ctx,
            ):
                raw += chunk
        except Exception as e:
            logger.error(f"Agent loop step {step} failed: {e}")
            yield LoopEvent(kind="final", summary=f"❌ Error: {e}", proposals=proposals)
            return

        action = parse_agent_action(raw)
        if action is None:
            consecutive_parse_failures += 1
            if consecutive_parse_failures >= 2 or is_last:
                # Degrade to exactly today's single-shot behavior: the raw
                # text IS the answer.
                yield LoopEvent(kind="final", summary=raw.strip() or "I couldn't complete that request.", proposals=proposals)
                return
            scratchpad.append(f"Step {step + 1}: (unparseable response) Observation: respond with ONLY one JSON action object.")
            continue
        consecutive_parse_failures = 0

        tool, args = action["tool"], action["args"]

        if tool not in tools_allowed:
            scratchpad.append(f"Step {step + 1}: {tool} not allowed here. Observation: choose one of {sorted(tools_allowed)}.")
            continue

        if tool == "finish":
            yield LoopEvent(kind="final", summary=args.get("summary") or "Done.", proposals=proposals)
            return

        yield LoopEvent(kind="trace", text=_trace_label(tool, args))
        observation, staged = _execute_tool(tool, args, latex_source, sections, search_space, strict_scope, selected_text)
        if staged and staged not in proposals:
            proposals.append(staged)
        scratchpad.append(f"Step {step + 1}: {tool}({args}) -> Observation: {_truncate(observation, _MAX_OBSERVATION_CHARS)}")
        scratchpad = _cap_scratchpad(scratchpad, _MAX_SCRATCHPAD_CHARS)

        if is_last:
            yield LoopEvent(kind="final", summary=_fallback_summary(proposals), proposals=proposals)
            return
