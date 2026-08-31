"""Intelligent agents for verifying and formatting specific LaTeX components based on a Template Knowledge Graph."""

import logging
import re
from app.ai.ollama_provider import OllamaProvider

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


async def format_section(section_title: str, section_content: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("heading_styles", "Use \\section{} and \\subsection{}")
    font_rules = _get_rules(kg).get("font_specifications", "")
    system = f"""You are a LaTeX Section Formatting Agent.
Format the provided section content according to these template rules:
Heading Rules: {rules}
Font Rules: {font_rules}
Return ONLY the formatted LaTeX text. Do not include \\begin{{document}} or explanations."""
    
    provider = OllamaProvider()
    # section_title goes inside \section{...} (a command argument, so
    # _safe_command_arg); section_content is body text, where a blank-line
    # paragraph break is fine structurally, so only _escape_latex_text.
    if not await provider.is_available():
        return f"\\section{{{_safe_command_arg(section_title)}}}\n{_escape_latex_text(section_content)}"

    prompt = f"Section Title: {section_title}\n\nContent:\n{section_content}"
    try:
        response = await provider.generate(prompt=prompt, system_prompt=system, temperature=0.1, max_tokens=3000, model_name=model_name)
        if _is_hallucinated(response, section_content):
            logger.warning("Section agent hallucinated. Falling back to raw text.")
            return f"\\section{{{_safe_command_arg(section_title)}}}\n{_escape_latex_text(section_content)}"
        return _clean_latex(response)
    except Exception as e:
        logger.warning(f"Section agent failed: {e}")
        return f"\\section{{{_safe_command_arg(section_title)}}}\n{_escape_latex_text(section_content)}"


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
    return False

def _clean_latex(text: str) -> str:
    """Remove markdown formatting from LLM response."""
    text = text.strip()
    if text.startswith("```latex"):
        text = text[8:]
    elif text.startswith("```tex"):
        text = text[6:]
    elif text.startswith("```"):
        text = text[3:]
    
    if text.endswith("```"):
        text = text[:-3]
        
    text = text.strip()
    
    # Strip \begin{document} and \end{document} as they should never be generated by section agents
    text = re.sub(r'\\begin\{document\}', '', text)
    text = re.sub(r'\\end\{document\}', '', text)
        
    return text.strip()
