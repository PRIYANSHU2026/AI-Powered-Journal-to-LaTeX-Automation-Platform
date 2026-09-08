"""Intelligent agents for verifying and formatting specific LaTeX components based on a Template Knowledge Graph."""

import logging
import re
from app.ai.ollama_provider import OllamaProvider
from app.ai.text_sanitize import clean_llm_latex_response

logger = logging.getLogger(__name__)


def _get_rules(kg: dict) -> dict:
    """Extract LLM rules or return empty dict."""
    return kg.get("llm_extracted_rules", {})


def _escape_latex_text(text: str) -> str:
    """Minimal LaTeX special-character escaping for raw fallback text
    (Ollama unavailable/failed/hallucinated, so this is going into the
    document completely unprocessed). Without this, a perfectly ordinary
    "&"/"%"/"_" in an email address or department name -- e.g.
    nomails1337@gmail.com already needs its "_" escaped the moment one
    appears -- breaks compilation outright.
    """
    if not text:
        return ""
    for ch, esc in (('\\', '\\textbackslash{}'), ('&', '\\&'), ('%', '\\%'),
                     ('#', '\\#'), ('_', '\\_'), ('{', '\\{'), ('}', '\\}'),
                     ('~', '\\textasciitilde{}'), ('^', '\\textasciicircum{}')):
        text = text.replace(ch, esc)
    return text


def _safe_command_arg(text: str) -> str:
    """Make raw text safe to sit inside a LaTeX command's {...} argument as
    a last-resort fallback -- e.g. \\author{...} or \\affiliation{...}.
    Unlike an environment (\\begin{abstract}...\\end{abstract}), a command
    ARGUMENT cannot contain a blank-line paragraph break; extraction
    commonly hands back multiple authors/departments/affiliations already
    joined with blank lines (mirroring how other multi-item content is
    joined elsewhere in this pipeline), and substituting that directly
    into \\author{{blob}} produced exactly "Paragraph ended before
    \\affiliation was complete." Collapses blank-line breaks into an
    explicit, valid LaTeX line break instead of leaving them as literal
    blank lines, then applies the same special-character escaping.
    """
    if not text:
        return ""
    # Escape each blank-line-separated segment BEFORE joining them with the
    # literal LaTeX line-break marker -- escaping the other way around
    # (join first, escape the whole result after) would also catch and
    # mangle the "\\" marker just inserted, since _escape_latex_text has no
    # way to tell it apart from a stray backslash in the original text.
    segments = re.split(r'\n\s*\n+', text.strip())
    escaped_segments = []
    for seg in segments:
        seg = re.sub(r'\s*\n\s*', ' ', seg)  # remaining single newlines -> space
        escaped_segments.append(_escape_latex_text(seg))
    return ' \\\\ '.join(escaped_segments)


async def verify_title_format(title: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("heading_styles", "Use standard \\title{}")
    system = f"""You are a LaTeX Title Formatting Agent.
Your job is to format the provided paper title according to these specific template rules: {rules}
Return ONLY the exact LaTeX code for the title (e.g. \\title{{My Title}}). Do not include any explanations or markdown blocks."""
    
    provider = OllamaProvider()
    if not await provider.is_available():
        return f"\\title{{{_safe_command_arg(title)}}}"

    try:
        response = await provider.generate(prompt=title, system_prompt=system, temperature=0.1, max_tokens=200, model_name=model_name)
        if _is_hallucinated(response, title):
            logger.warning("Title agent hallucinated. Falling back to raw text.")
            return f"\\title{{{_safe_command_arg(title)}}}"
        return _clean_latex(response)
    except Exception as e:
        logger.warning(f"Title agent failed: {e}")
        return f"\\title{{{_safe_command_arg(title)}}}"


async def verify_author_format(authors: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("author_block_structure", "Use standard \\author{}")
    affil_rules = _get_rules(kg).get("affiliation_formatting", "")
    system = f"""You are a LaTeX Author Formatting Agent.
Your job is to format the provided author list into valid LaTeX according to these template rules:
Author Rules: {rules}
Affiliation Rules: {affil_rules}
Return ONLY the exact LaTeX code (e.g. \\author{{...}} or \\IEEEauthorblockN{{...}}). Do not include explanations."""
    
    provider = OllamaProvider()
    if not await provider.is_available():
        return f"\\author{{{_safe_command_arg(authors)}}}"

    try:
        response = await provider.generate(prompt=authors, system_prompt=system, temperature=0.1, max_tokens=500, model_name=model_name)
        if _is_hallucinated(response, authors):
            logger.warning("Author agent hallucinated. Falling back to raw text.")
            return f"\\author{{{_safe_command_arg(authors)}}}"
        return _clean_latex(response)
    except Exception as e:
        logger.warning(f"Author agent failed: {e}")
        return f"\\author{{{_safe_command_arg(authors)}}}"


async def verify_abstract_format(abstract: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("abstract_rules", "Use standard \\begin{abstract}...\\end{abstract}")
    system = f"""You are a LaTeX Abstract Formatting Agent.
Format the provided abstract text according to these template rules: {rules}
Return ONLY the exact LaTeX code including the abstract environment. Do not include explanations."""
    
    provider = OllamaProvider()
    # \begin{abstract}...\end{abstract} is an ENVIRONMENT, not a command
    # argument -- a blank-line paragraph break inside it is structurally
    # fine (unlike \author{}/\title{}), so only special-character escaping
    # is needed here, via _escape_latex_text rather than _safe_command_arg.
    if not await provider.is_available():
        return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"

    try:
        response = await provider.generate(prompt=abstract, system_prompt=system, temperature=0.1, max_tokens=1000, model_name=model_name)
        if _is_hallucinated(response, abstract):
            logger.warning("Abstract agent hallucinated. Falling back to raw text.")
            return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"
        return _clean_latex(response)
    except Exception as e:
        logger.warning(f"Abstract agent failed: {e}")
        return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"


_SYNTHESIS_SPECS = {
    "keywords": (
        "4-6 comma-separated index terms drawn strictly from the paper's own "
        "subject matter. Output ONLY the terms themselves, comma-separated, "
        "with no heading, no LaTeX environment and no trailing period."
    ),
    "abstract": (
        "a single-paragraph abstract of 120-200 words summarising the paper's "
        "problem, method, and findings. Output ONLY the paragraph text, with "
        "no heading and no LaTeX environment."
    ),
}


async def synthesize_missing_element(
    element: str, context: str, kg: dict, model_name: str | None = None
) -> str | None:
    """Write a front-matter element the TEMPLATE requires but the source
    document never provided (e.g. an uploaded manuscript with no keywords
    line being fitted into a template whose class mandates one).

    Only ever called when the element is genuinely absent -- it never
    overwrites or "improves" something the author actually wrote. Returns
    None if the model is unavailable or its answer looks unusable, so the
    caller can simply carry on without the element rather than emit a
    fabricated-looking or malformed block.
    """
    spec = _SYNTHESIS_SPECS.get(element)
    if not spec or not context.strip():
        return None

    system = (
        f"You are writing the missing {element} for an academic paper that is "
        f"being typeset into a journal template which requires one.\n"
        f"Produce {spec}\n"
        f"Base it ONLY on the provided paper content. Do not invent results, "
        f"numbers, or claims that are not present. No preamble, no explanation."
    )

    provider = OllamaProvider()
    if not await provider.is_available():
        return None
    try:
        response = await provider.generate(
            prompt=context[:8000],
            system_prompt=system,
            temperature=0.2,
            max_tokens=600,
            model_name=model_name,
        )
        cleaned = _clean_latex(response)
        # A synthesized element is optional by definition, so anything that
        # comes back empty, prompt-bleed, or implausibly long for its kind
        # is discarded rather than risked in the document.
        if not cleaned or _is_hallucinated(cleaned):
            return None
        if element == "keywords" and len(cleaned) > 300:
            return None
        return _escape_latex_text(cleaned) if element == "keywords" else cleaned
    except Exception as e:
        logger.warning(f"Synthesis agent failed for '{element}': {e}")
        return None


async def format_section(section_title: str, section_content: str, kg: dict, model_name: str | None = None) -> str:
    """Reformat one section's PROSE only.

    This used to also ask the model to produce the section's own
    \\section{}/\\subsection{} heading (per a "Heading Rules" instruction)
    -- but _build_body_sections ALWAYS adds that heading itself,
    deterministically, for every section, regardless of what's in the
    content it's given. The result was a duplicated heading in the final
    document for every AI-formatted custom-template section. It also had
    no instruction at all about figures/tables/equations, unlike the
    built-in-template prompts -- so nothing stopped the model (especially
    a thorough reasoning model) from rewording or dropping an existing
    "Figure N"/"Table N" mention while reformatting a paragraph, which is
    exactly the text _build_body_sections's placement step searches for to
    know where to insert the real figure/table. When that search finds
    nothing, every figure/table/equation falls through to the
    end-of-document fallback instead of being interleaved where it
    belongs -- this is what "images/tables going to last" in custom
    templates traces back to. Both are fixed the same way the built-in
    Springer prompt already was: narrow this agent's job to prose only,
    and tell it explicitly to leave existing figure/table/equation
    mentions untouched.
    """
    font_rules = _get_rules(kg).get("font_specifications", "")
    system = f"""You are a LaTeX prose formatting agent. Your only job is to reformat the given section's body text into clean LaTeX prose, following this style guidance: {font_rules}

Do NOT include a \\section{{}}, \\subsection{{}}, or any other heading command in your output -- the heading is added automatically elsewhere. Output ONLY the body text.
Do NOT create \\begin{{figure}}, \\begin{{table}}, or \\begin{{equation}} blocks. A separate, deterministic step places every figure, table, and equation automatically after you finish, using the real extracted image/table/equation data -- never anything you produce.
Do NOT remove, rewrite, or reword any existing "Figure N" / "Table N" / "Eq. N" mention in the text -- leave every such mention exactly as it is, verbatim. That deterministic placement step depends on finding that exact text to know where each figure/table belongs; rewording it (even just paraphrasing "as shown in Figure 1") is what causes figures and tables to end up dumped at the end of the document instead of next to the text that discusses them.
Return ONLY the formatted LaTeX body text. Do not include \\begin{{document}} or explanations."""

    provider = OllamaProvider()
    if not await provider.is_available():
        return _escape_latex_text(section_content)

    prompt = f"This is the '{section_title}' section. Content:\n{section_content}"
    try:
        response = await provider.generate(prompt=prompt, system_prompt=system, temperature=0.1, max_tokens=3000, model_name=model_name)
        if _is_hallucinated(response, section_content):
            logger.warning("Section agent hallucinated. Falling back to raw text.")
            return _escape_latex_text(section_content)
        if _has_forbidden_media_construct(response):
            logger.warning("Section agent invented a figure/table/equation block despite instructions not to. Falling back to raw text so existing Figure/Table mentions are preserved.")
            return _escape_latex_text(section_content)
        if not _media_mentions_preserved(section_content, response):
            logger.warning("Section agent altered or removed an existing Figure/Table/Eq mention despite instructions not to. Falling back to raw text.")
            return _escape_latex_text(section_content)
        return _clean_latex(response)
    except Exception as e:
        logger.warning(f"Section agent failed: {e}")
        return _escape_latex_text(section_content)


async def format_references(references: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("reference_formatting", "Use standard \\begin{thebibliography}{10}")
    system = f"""You are a LaTeX Reference Formatting Agent.
Format the provided list of references into a LaTeX bibliography according to these rules: {rules}
Return ONLY the exact LaTeX code (usually \\begin{{thebibliography}}...\\end{{thebibliography}}). Do not include explanations."""
    
    provider = OllamaProvider()
    if not await provider.is_available():
        from app.agents.reference_agent import reference_agent
        return f"\\begin{{thebibliography}}{{10}}\n{reference_agent.process_references(references)}\n\\end{{thebibliography}}"
        
    try:
        response = await provider.generate(prompt=references, system_prompt=system, temperature=0.1, max_tokens=2000, model_name=model_name)
        if _is_hallucinated(response, references):
            logger.warning("Reference agent hallucinated. Falling back to raw text.")
            from app.agents.reference_agent import reference_agent
            return f"\\begin{{thebibliography}}{{10}}\n{reference_agent.process_references(references)}\n\\end{{thebibliography}}"
        return _clean_latex(response)
    except Exception as e:
        logger.warning(f"Reference agent failed: {e}")
        from app.agents.reference_agent import reference_agent
        return f"\\begin{{thebibliography}}{{10}}\n{reference_agent.process_references(references)}\n\\end{{thebibliography}}"


_FORBIDDEN_SECTION_CONSTRUCTS = (
    "\\begin{figure}", "\\begin{figure*}", "\\begin{table}", "\\begin{table*}",
    "\\begin{equation}", "\\begin{tabular}", "\\includegraphics",
)


_MEDIA_MENTION_RE = re.compile(
    r'(?:fig\.?|figure)\s*~?\s*\d+|\btable\s*~?\s*(?:\d+|[IVXLCDM]+)\b|(?:eq\.?|equation)\s*~?\s*\(?\d+\)?',
    re.IGNORECASE,
)


def _media_mentions_preserved(original: str, response: str) -> bool:
    """True if every "Figure N"/"Table N"/"Eq. N" mention found in the
    original section text still appears, verbatim, in the reformatted
    response. _build_body_sections's placement step depends on finding
    these exact substrings to know where each real figure/table/equation
    belongs. A model can comply with "don't invent \\begin{figure}
    blocks" while still silently rewording a mention, or "helpfully"
    wrapping it in its own \\ref{} command pointing at a label that
    doesn't actually exist anywhere in the document (it has no way to
    know the real one) -- directly observed both. Either one breaks the
    same downstream detection just as thoroughly as inventing a whole
    block does, so this checks for exact substring survival rather than
    trusting the model complied.
    """
    return all(m in response for m in _MEDIA_MENTION_RE.findall(original))


def _has_forbidden_media_construct(text: str) -> bool:
    """True if a section-reformat response invented its own figure/table/
    equation block despite being told not to. Prompt instructions alone
    turned out not to be reliable -- directly observed a model produce
    \\includegraphics and a fabricated \\begin{tabular} (with invented
    numbers, nowhere in the source) instead of leaving the original
    "Figure 1"/"Table 1" text mention alone, despite the system prompt
    explicitly saying not to. This is the deterministic backstop: reject
    the response outright regardless of what the model was told, rather
    than trust it was followed.
    """
    return any(c in text for c in _FORBIDDEN_SECTION_CONSTRUCTS)


def _is_hallucinated(text: str, original: str = "") -> bool:
    """Detect if the LLM output is unusable — empty or truncated (a small
    model silently failing or giving up partway through an instruction is
    common, and either would otherwise overwrite real content with a blank
    or a stub), prompt bleed, or a repetitive loop.

    `original` is the source text the model was asked to reformat — a
    faithful reformat should land in the same ballpark length. Pass it
    whenever available so a response that's merely a short truncated
    fragment (not empty, so a length-only check would miss it) is also
    caught, instead of silently replacing the real content.
    """
    if not text or len(text.strip()) < 5:
        return True
    if original and len(original.strip()) > 20 and len(text.strip()) < len(original.strip()) * 0.5:
        return True
    if "You are a LaTeX" in text or "Formatting Agent" in text:
        return True
    if text.count("\\begin{itemize}") > 5 or text.count("\\begin{enumerate}") > 5:
        return True
    if _REFUSAL_OR_PLACEHOLDER_RE.search(text):
        # The model answered ABOUT the task instead of doing it -- "I'm
        # sorry, but I cannot proceed further without additional details
        # about the experimental_setup section..." and "[The formatted
        # content will appear here]" both reached a real generated paper
        # and were typeset into the PDF as if they were the author's own
        # prose. Falling back to the source text is always better than
        # publishing the model's apology.
        return True
    if not _braces_balanced(text):
        # An unbalanced brace is unconditionally fatal once this text is
        # substituted into a template command argument: the class's
        # \IEEEtitleabstractindextext{...} wrapper (and any equivalent)
        # then runs away to end-of-file looking for its closing brace,
        # producing "File ended while scanning use of ..." / "Emergency
        # stop" and no PDF at all. Observed on a real generated abstract.
        # Treat it as unusable so the caller falls back to the safely
        # escaped source text instead.
        return True
    return False


# Phrases that mean the model talked ABOUT the task instead of performing
# it. All of these were observed verbatim inside a generated paper.
_REFUSAL_OR_PLACEHOLDER_RE = re.compile(
    r"(?i)("
    r"i'?m sorry|i am sorry|i cannot|i can'?t\b|as an ai\b|"
    r"please provide|provide the specific content|"
    r"without additional details|"
    r"\[the formatted content|\[insert |\[your .{0,30}here\]|"
    r"content follows below|will appear here"
    r")"
)


def _braces_balanced(text: str) -> bool:
    """True if { and } pair up, ignoring escaped \\{ and \\} and anything
    after a comment character."""
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2  # skip any escaped char, including \{ and \}
            continue
        if ch == "%":
            nl = text.find("\n", i)
            if nl == -1:
                break
            i = nl + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0

def _clean_latex(text: str) -> str:
    """Remove markdown formatting and conversational filler from an LLM
    response before it goes into the document. This used to only strip a
    code fence when the response STARTED with one and had no filler-line
    detection at all -- a response like "Here is the formatted LaTeX code
    for your abstract:\\n\\n```\\n...\\n```" (the model narrating its
    output instead of just returning it, common enough that
    api/v1/latex.py's per-section pipeline already had to guard against
    it) sailed straight through untouched and landed verbatim inside
    \\begin{abstract}...\\end{abstract} in a real compiled document.
    Reuses that same, more thoroughly-tested cleanup via
    clean_llm_latex_response rather than re-solving it here independently
    a second time, which is how the two drifted apart in the first place.
    """
    text = clean_llm_latex_response(text)

    # Strip \begin{document} and \end{document} as they should never be generated by section agents
    text = re.sub(r'\\begin\{document\}', '', text)
    text = re.sub(r'\\end\{document\}', '', text)

    return text.strip()
