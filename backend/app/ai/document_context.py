"""Document context building for the AI chat/agent — relocated verbatim from
app/api/v1/chat.py so both chat.py and agent_loop.py can import these without
a circular dependency (agent_loop.py's tools need the same context-building
and template-knowledge-graph helpers chat.py's context builders use).
"""

import re

from app.services.template_filler import _escape_latex, _strip_float_environments, _strip_latex_wrappers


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


def detect_environment(latex_source: str, offset: int) -> str | None:
    """Stack-based scan of \\begin{X}/\\end{X} tokens up to `offset`, returning
    the innermost currently-open environment name (e.g. "table", "equation",
    "figure") or None if the offset isn't inside one. Lets the model know
    when a selection lives inside a table/figure/equation so it preserves
    that structure instead of, say, converting a table into a paragraph.
    """
    stack: list[str] = []
    for m in re.finditer(r'\\(begin|end)\{([a-zA-Z*]+)\}', latex_source):
        if m.start() > offset:
            break
        kind, env = m.group(1), m.group(2)
        if kind == "begin":
            stack.append(env)
        elif stack and stack[-1] == env:
            stack.pop()
    return stack[-1] if stack else None


def _locate_section_in_latex(latex_source: str, sec: dict) -> int | None:
    """Best-effort: find roughly where a classified section's content
    starts within the compiled LaTeX, so a long document's truncated
    context window can be centered on the relevant area instead of just
    keeping the start of the file (which silently hides anything past the
    cutoff from the model — it can then only ever hallucinate an "old"
    anchor for that section, guaranteed to fail to match).
    """
    heading = (sec.get("heading") or "").strip()
    sec_type = (sec.get("type") or "").strip()
    for candidate in filter(None, [heading, sec_type.replace("_", " ").title()]):
        pattern = re.escape(candidate)
        m = re.search(rf'\\(?:sub)*section\*?\{{[^}}]*{pattern}[^}}]*\}}', latex_source, re.IGNORECASE)
        if m:
            return m.start()

    # No matching \section{} heading (e.g. abstract/keywords, which aren't
    # rendered as sections) — fall back to a distinctive content snippet.
    content = (sec.get("content") or "").strip()
    if content:
        snippet = " ".join(content.split()[:8])[:40]
        if len(snippet) >= 20:
            idx = latex_source.lower().find(snippet.lower())
            if idx != -1:
                return idx
    return None


def _section_span_in_latex(latex_source: str, sec: dict) -> tuple[int, int] | None:
    """Extend _locate_section_in_latex (which only finds a section's START)
    to find its full span, up to the next \\(sub)*section{...} — used by the
    read_section agent tool to return a section's complete, real, current
    content instead of just knowing where it begins.
    """
    start = _locate_section_in_latex(latex_source, sec)
    if start is None:
        return None
    m = re.search(r'\\(?:sub)*section\*?\{', latex_source[start + 1:])
    end = start + 1 + m.start() if m else len(latex_source)
    return start, end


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
        truncated = None
        if len(latex_source) > LATEX_BUDGET and relevant:
            # A blind [:LATEX_BUDGET] truncation from byte 0 means a section
            # that lives PAST the cutoff (Results/Discussion/Conclusion/
            # References, on any paper long enough to exceed this budget)
            # is simply never shown to the model at all — it can only ever
            # hallucinate an "old" anchor for it, which is exactly what
            # "couldn't locate the text to replace" downstream means. Locate
            # roughly where the section the user is actually asking about
            # lives, and center the window there instead.
            loc = _locate_section_in_latex(latex_source, relevant[0])
            if loc is not None:
                before_radius = LATEX_BUDGET // 4
                start = max(0, loc - before_radius)
                end = min(len(latex_source), start + LATEX_BUDGET)
                window = latex_source[start:end]
                prefix = f"% ... [{start} earlier characters omitted] ...\n" if start > 0 else ""
                suffix = f"\n% ... [{len(latex_source) - end} more characters omitted] ..." if end < len(latex_source) else ""
                truncated = prefix + window + suffix
        if truncated is None:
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


def _extract_local_window(latex_source: str, selected_text: str, radius: int) -> str:
    """A small window of LaTeX immediately around `selected_text` — plus the
    nearest enclosing \\(sub)*section{...} heading it falls under — instead
    of the whole document. This is what keeps a right-click scoped action's
    context small while still respecting the surrounding syntax and section
    hierarchy the selection lives in.
    """
    if not latex_source or not selected_text:
        return ""
    idx = latex_source.find(selected_text)
    if idx == -1:
        return ""
    start = max(0, idx - radius)
    end = min(len(latex_source), idx + len(selected_text) + radius)
    window = latex_source[start:end]

    heading_match = None
    for m in re.finditer(r'\\(?:sub)*section\*?\{[^}]*\}', latex_source[:idx]):
        heading_match = m
    prefix = f"[Nearest section heading before the selection: {heading_match.group(0)}]\n\n" if heading_match else ""
    return prefix + window


def _build_scoped_context(
    project, selected_text: str | None, latex_source: str | None,
    template_code: str | None, is_lightweight: bool, environment: str | None = None,
) -> str:
    """Minimal context for a right-click scoped action — the template's
    structure plus a small local LaTeX window, never the whole-document
    outline/relevant-section dump that _build_document_context sends. A
    lightweight model gets an especially small window; a reasoning-capable
    model gets a larger one, since it can actually make good use of it.
    """
    parts = [f"Project: {project.title or 'Untitled'}"]

    template_structure = _summarize_template_structure(template_code)
    if template_structure:
        parts.append(template_structure)

    radius = 400 if is_lightweight else 2000
    window = _extract_local_window(latex_source or "", selected_text or "", radius)
    if window:
        parts.append(f"\n--- SURROUNDING LATEX CONTEXT (local only — NOT the full document) ---\n{window}")

    if environment:
        parts.append(
            f"\n[The selection is inside a '{environment}' environment — preserve its structure "
            "(e.g. table/figure/equation layout, row/column syntax) unless the user explicitly "
            "asks to change it. Never convert it into a different kind of content, like plain "
            "prose, just because that's more familiar.]"
        )

    return "\n".join(parts)
