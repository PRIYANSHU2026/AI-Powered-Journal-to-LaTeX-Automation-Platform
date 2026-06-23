"""Template filler — programmatic LaTeX code generation by copy-pasting content into templates.

Core filling is instant (no AI). Optional AI-enhance for specific sections via Ollama.
"""

import re
import logging
from typing import Optional
from app.core import settings
from app.ai.ollama_provider import OllamaProvider
from app.agents.reference_agent import reference_agent
from app.agents.table_agent import table_agent
from app.agents.figure_agent import figure_agent
from app.agents.equation_agent import equation_agent
from app.agents.algorithm_agent import algorithm_agent

logger = logging.getLogger(__name__)


def _escape_latex(text: str) -> str:
    """Escape special LaTeX characters in user content.
    
    Carefully avoids double-escaping and preserves intentional LaTeX commands.
    Converts double newlines to LaTeX paragraph breaks.
    """
    if not text:
        return ""
    
    # Don't escape if it already looks like LaTeX code (has structural commands)
    if "\\begin{" in text or "\\section" in text or "\\documentclass" in text:
        return text
    
    result = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == '\\':
            # Check if this is already a LaTeX command
            if i + 1 < len(text) and text[i+1].isalpha():
                # Looks like a LaTeX command, preserve it
                result.append(ch)
            else:
                result.append(r'\textbackslash{}')
        elif ch == '&':
            result.append(r'\&')
        elif ch == '%':
            result.append(r'\%')
        elif ch == '$':
            result.append(r'\$')
        elif ch == '#':
            result.append(r'\#')
        elif ch == '_':
            result.append(r'\_')
        elif ch == '~':
            result.append(r'\textasciitilde{}')
        elif ch == '^':
            result.append(r'\textasciicircum{}')
        else:
            result.append(ch)
        i += 1
    
    escaped = ''.join(result)
    
    # Normalize paragraph breaks: double newlines → LaTeX paragraph break
    # Single newlines inside paragraphs are kept as-is
    escaped = re.sub(r'\n{3,}', '\n\n', escaped)  # Collapse multiple blank lines
    
    return escaped


def _strip_latex_wrappers(text: str) -> str:
    """Strip out hallucinated LaTeX document wrappers from AI-generated section content."""
    if not text:
        return ""
    
    # Remove \documentclass{...} or \documentclass[...]{...}
    text = re.sub(r'\\documentclass(\[[^\]]*\])?\{[^}]*\}', '', text)
    
    # Remove \usepackage{...} or \usepackage[...]{...}
    text = re.sub(r'\\usepackage(\[[^\]]*\])?\{[^}]*\}', '', text)
    
    # Remove \begin{document} and \end{document}
    text = re.sub(r'\\begin\{document\}', '', text)
    text = re.sub(r'\\end\{document\}', '', text)
    
    # Strip any leading/trailing whitespace that might be left over
    return text.strip()


def _make_label(heading: str) -> str:
    """Create a LaTeX label from a heading."""
    label = re.sub(r"[^a-z0-9]+", "_", heading.lower().strip())
    return label.strip("_")


def _parse_authors_for_ieee(raw_authors: str, sections: list = None) -> str:
    """Parse raw author text or structured author blocks into IEEE \\IEEEauthorblockN format."""
    
    names = []
    affiliations = []
    emails = []
    orcids = []
    
    # Try to extract from structured sections first if available
    if sections:
        for sec in sections:
            type_lower = sec.get("type", "").lower()
            if type_lower == "author":
                names.append(sec.get("content", "").strip())
            elif type_lower == "affiliation":
                affiliations.append(sec.get("content", "").strip())
            elif type_lower == "email":
                emails.append(sec.get("content", "").strip())
            elif type_lower == "orcid":
                orcids.append(sec.get("content", "").strip())
                
    # If structured data found names, use it
    if names:
        author_blocks = []
        for i, name in enumerate(names):
            safe_name = _escape_latex(name)
            block = f"\\IEEEauthorblockN{{{safe_name}}}"
            
            # Map affiliations/emails sequentially
            if i < len(affiliations):
                block += f"\n\\IEEEauthorblockA{{\\textit{{{_escape_latex(affiliations[i])}}}}}"
            elif affiliations:
                block += f"\n\\IEEEauthorblockA{{\\textit{{{_escape_latex(affiliations[0])}}}}}"
                
            if i < len(emails):
                block += f"\n\\IEEEauthorblockA{{{_escape_latex(emails[i])}}}"
            if i < len(orcids):
                block += f"\n\\IEEEauthorblockA{{ORCID: {_escape_latex(orcids[i])}}}"
                
            author_blocks.append(block)
        return "\n\\and\n".join(author_blocks)

    # Fallback to string parsing if no structured blocks
    if not raw_authors.strip():
        return "Author Name"
    
    lines = [l.strip() for l in raw_authors.strip().split('\n') if l.strip()]
    for line in lines:
        if re.search(r'orcid|https?://', line, re.IGNORECASE):
            orcids.append(line)
            continue
        if re.search(r'email:\s*\S+@\S+', line, re.IGNORECASE):
            emails.append(line)
            continue
        if '@' in line and len(line) < 60:
            emails.append(line)
            continue
        if re.search(r'department|university|institute|college|school of', line, re.IGNORECASE):
            affiliations.append(line)
            continue
        cleaned = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\d,\s]+$', '', line).strip()
        cleaned = re.sub(r'^[\d¹²³⁴⁵⁶⁷⁸⁹⁰\s]+', '', cleaned).strip()
        if cleaned and len(cleaned) < 50 and not re.search(r'department|email|university', cleaned, re.IGNORECASE):
            names.append(cleaned)
    
    if not names:
        return _escape_latex(lines[0]) if lines else "Author Name"
    
    author_blocks = []
    for i, name in enumerate(names):
        aff = affiliations[i] if i < len(affiliations) else (affiliations[0] if affiliations else "")
        safe_name = _escape_latex(name)
        safe_aff = _escape_latex(aff)
        block = f"\\IEEEauthorblockN{{{safe_name}}}"
        if safe_aff:
            block += f"\n\\IEEEauthorblockA{{\\textit{{{safe_aff}}}}}"
        author_blocks.append(block)
    
    return "\n\\and\n".join(author_blocks)


def _format_keywords_elsevier(keywords_text: str) -> str:
    """Format keywords for Elsevier with \\sep."""
    parts = re.split(r"[,;]|\s*\\sep\s*", keywords_text)
    return " \\sep ".join(p.strip() for p in parts if p.strip())


def _format_keywords_springer(keywords_text: str) -> str:
    """Format keywords for Springer with \\and."""
    parts = re.split(r"[,;]", keywords_text)
    return " \\and ".join(p.strip() for p in parts if p.strip())


# Section heading mapping
SECTION_HEADING_MAP = {
    "abstract": "Abstract",
    "keywords": "Keywords",
    "introduction": "Introduction",
    "literature_review": "Related Work",
    "methodology": "Methodology",
    "experimental_setup": "Experimental Setup",
    "results": "Results",
    "discussion": "Discussion",
    "conclusion": "Conclusion",
    "future_work": "Future Work",
    "acknowledgments": "Acknowledgments",
    "references": "References",
}


def fill_template(
    classified: dict,
    template_type: str = "ieee",
    image_filenames: list[str] | None = None,
    custom_template_code: str | None = None,
) -> str:
    """Fill a LaTeX template with classified sections.

    Args:
        classified: Output from section_classifier.classify_sections()
        template_type: One of "ieee", "springer", "acm", "elsevier", "nature"
        image_filenames: List of uploaded image filenames to include
        custom_template_code: If provided, use this template code instead of the
            built-in one. Must contain {{TITLE}}, {{AUTHORS}}, {{ABSTRACT}},
            {{KEYWORDS}}, {{BODY}}, {{REFERENCES}} placeholders.

    Returns:
        Complete LaTeX document as a string
    """
    title = classified.get("title", "Untitled Paper")
    authors = classified.get("authors", "Author Name")
    sections = classified.get("sections", [])

    # Build sections lookup
    sections_by_type = {}
    for sec in sections:
        sections_by_type[sec["type"]] = sec
        
    # Inject structural metadata into sections_by_type so templates can access them
    sections_by_type["tables"] = classified.get("tables", [])
    sections_by_type["figures"] = classified.get("figures", [])
    sections_by_type["equations"] = classified.get("equations", [])

    # If custom template code is provided, use the placeholder substitution engine
    if custom_template_code and "{{TITLE}}" in custom_template_code:
        return _fill_with_placeholders(
            custom_template_code, title, authors, sections, sections_by_type, image_filenames
        )

    # Otherwise check if the built-in template for this type has placeholders
    from app.journal_templates.ieee import IEEE_CONFIG
    from app.journal_templates.acm import ACM_CONFIG
    from app.journal_templates.springer import SPRINGER_CONFIG
    from app.journal_templates.elsevier import ELSEVIER_CONFIG
    from app.journal_templates.nature import NATURE_CONFIG

    TEMPLATE_MAP = {
        "ieee": IEEE_CONFIG,
        "acm": ACM_CONFIG,
        "springer": SPRINGER_CONFIG,
        "elsevier": ELSEVIER_CONFIG,
        "nature": NATURE_CONFIG,
    }
    tpl_config = TEMPLATE_MAP.get(template_type, IEEE_CONFIG)
    template_code = tpl_config.get("template_code", "")

    if template_code and "{{TITLE}}" in template_code:
        return _fill_with_placeholders(
            template_code, title, authors, sections, sections_by_type, image_filenames
        )

    # Fallback: legacy per-template Python filler functions
    fillers = {
        "ieee": _fill_ieee,
        "springer": _fill_springer,
        "acm": _fill_acm,
        "elsevier": _fill_elsevier,
        "nature": _fill_nature,
    }
    filler = fillers.get(template_type, _fill_ieee)
    return filler(title, authors, sections, sections_by_type, image_filenames)


def _fill_with_placeholders(
    template_code: str,
    title: str,
    authors: str,
    sections: list,
    sections_by_type: dict,
    image_filenames: list[str] | None,
) -> str:
    """Fill a template that uses {{PLACEHOLDER}} syntax."""

    safe_title = _escape_latex(title)
    author_block = _parse_authors_for_ieee(authors, sections)

    abstract_raw = sections_by_type.get("abstract", {}).get("content", "")
    abstract = _escape_latex(_strip_latex_wrappers(abstract_raw))

    keywords_raw = sections_by_type.get("keywords", {}).get("content", "")
    keywords = _escape_latex(_strip_latex_wrappers(keywords_raw))

    # 2. Extract Document JSON Metadata
    # We now have access to rich structural components extracted by Phase 1 PyMuPDF
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    
    # Extract any code/algorithm blocks from AI classifier output
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]
    
    # Process structured elements via Multi-Agent Processing (Phase 2)
    # We will inject these inline inside _build_body_sections
    
    # 3. Process the Body (Text sections)
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    
    # The inline items are already added inside _build_body_sections.
    # No need to append them to the end anymore.

    # 4. Extract and Format References via Reference Agent
    references_raw = sections_by_type.get("references", {}).get("content", "")
    ref_items = reference_agent.process_references(references_raw) if references_raw else ""

    result = template_code
    result = result.replace("{{TITLE}}", safe_title)
    result = result.replace("{{AUTHORS}}", author_block)
    result = result.replace("{{ABSTRACT}}", abstract)
    result = result.replace("{{KEYWORDS}}", keywords)
    result = result.replace("{{BODY}}", body)
    
    if not ref_items:
        # If no references found, remove the empty bibliography block to prevent "missing \item" LaTeX errors
        import re
        result = re.sub(r'\\begin\{thebibliography\}\{.*?\}\s*\{\{REFERENCES\}\}\s*\\end\{thebibliography\}', '', result)
        result = result.replace("{{REFERENCES}}", "")
    else:
        result = result.replace("{{REFERENCES}}", ref_items)

    return result


def _build_body_sections(sections: list, sections_by_type: dict, image_filenames: list[str] | None, tables: list = None, figures: list = None, equations: list = None, algorithms: list = None, starred: bool = False) -> str:
    """Build the body sections (everything except abstract, keywords, references), interweaving media."""
    skip_types = {"abstract", "keywords", "references", "acknowledgments", "author", "affiliation", "email", "orcid"}
    body_parts = []
    
    tables = tables or []
    figures = figures or []
    equations = equations or []
    algorithms = algorithms or []
    
    star = "*" if starred else ""

    # Estimate roughly where elements go by evenly distributing them across sections
    # In a real pipeline, we'd use 'block_id' or 'page' mappings
    num_sections = max(1, len([s for s in sections if s["type"] not in skip_types]))
    
    # Simple distribution queues
    t_queue = list(tables)
    f_queue = list(figures)
    e_queue = list(equations)
    a_queue = list(algorithms)

    for sec in sections:
        if sec["type"] in skip_types:
            continue
            
        heading = SECTION_HEADING_MAP.get(sec["type"].lower(), sec.get("heading", "Section"))
        label = _make_label(heading)
        content_raw = sec.get("content", "")
        content_stripped = _strip_latex_wrappers(content_raw)
        content = _escape_latex(content_stripped)
        
        body_parts.append(f"\\section{star}{{{heading}}}")
        body_parts.append(f"\\label{{sec:{label}}}")
        body_parts.append(content)
        
        # Inject an item from each queue if available
        if t_queue:
            t = t_queue.pop(0)
            body_parts.append("\n" + table_agent.process_all([t]) + "\n")
        if f_queue:
            f = f_queue.pop(0)
            # Find the actual filename if we have image_filenames
            if image_filenames:
                for name in image_filenames:
                    if name.startswith(f["id"]):
                        f["id"] = name.rsplit('.', 1)[0]
            body_parts.append("\n" + figure_agent.process_all([f]) + "\n")
        if e_queue:
            e = e_queue.pop(0)
            body_parts.append("\n" + equation_agent.process_all([e]) + "\n")
        if a_queue:
            a = a_queue.pop(0)
            body_parts.append("\n" + algorithm_agent.process_all([a]) + "\n")
            
        body_parts.append("")

    # If any leftovers remain, append them to the final section
    if t_queue or f_queue or e_queue or a_queue:
        if t_queue: body_parts.append("\n" + table_agent.process_all(t_queue))
        if f_queue: body_parts.append("\n" + figure_agent.process_all(f_queue))
        if e_queue: body_parts.append("\n" + equation_agent.process_all(e_queue))
        if a_queue: body_parts.append("\n" + algorithm_agent.process_all(a_queue))

    return "\n".join(body_parts)


def _fill_ieee(title, authors, sections, sections_by_type, image_filenames):
    abstract = _escape_latex(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", "")))
    keywords = _escape_latex(_strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")

    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]
    
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    
    author_block = _parse_authors_for_ieee(authors, sections)
    ref_items = reference_agent.process_references(references) if references else ""
    safe_title = _escape_latex(title)

    return f"""\\documentclass[conference]{{IEEEtran}}
\\IEEEoverridecommandlockouts
\\usepackage{{cite}}
\\usepackage{{amsmath,amssymb,amsfonts}}
\\usepackage{{algorithmic}}
\\usepackage{{graphicx}}
\\usepackage{{textcomp}}
\\usepackage{{xcolor}}
\\usepackage{{hyperref}}
\\usepackage{{booktabs}}

\\title{{{safe_title}}}

\\author{{{author_block}}}

\\begin{{document}}

\\maketitle

\\begin{{abstract}}
{abstract}
\\end{{abstract}}

\\begin{{IEEEkeywords}}
{keywords}
\\end{{IEEEkeywords}}

{body}

\\begin{{thebibliography}}{{99}}
{ref_items}
\\end{{thebibliography}}

\\end{{document}}
"""


def _fill_springer(title, authors, sections, sections_by_type, image_filenames):
    abstract = _escape_latex(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", "")))
    keywords = _strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", ""))
    acknowledgments = _escape_latex(_strip_latex_wrappers(sections_by_type.get("acknowledgments", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]
    
    kw_formatted = _format_keywords_springer(keywords) if keywords else ""
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    ref_items = reference_agent.process_references(references) if references else ""
    safe_title = _escape_latex(title)
    safe_authors = _escape_latex(authors.split('\n')[0]) if authors else "Author Name"

    ack_block = ""
    if acknowledgments:
        ack_block = f"""
\\begin{{acknowledgements}}
{acknowledgments}
\\end{{acknowledgements}}
"""

    return f"""\\documentclass{{svjour3}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath,amssymb}}
\\usepackage{{booktabs}}
\\usepackage{{hyperref}}
\\usepackage{{natbib}}

\\journalname{{Journal Name}}

\\begin{{document}}

\\title{{{safe_title}}}

\\author{{{safe_authors}}}

\\maketitle

\\begin{{abstract}}
{abstract}
\\keywords{{{kw_formatted}}}
\\end{{abstract}}

{body}

{ack_block}

\\begin{{thebibliography}}{{99}}
{ref_items}
\\end{{thebibliography}}

\\end{{document}}
"""


def _fill_acm(title, authors, sections, sections_by_type, image_filenames):
    abstract = _escape_latex(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", "")))
    keywords = _escape_latex(_strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    ref_items = reference_agent.process_references(references) if references else ""
    safe_title = _escape_latex(title)
    safe_authors = _escape_latex(authors.split('\n')[0]) if authors else "Author Name"

    return f"""\\documentclass[sigconf]{{acmart}}

\\begin{{document}}

\\title{{{safe_title}}}

\\author{{{safe_authors}}}

\\begin{{abstract}}
{abstract}
\\end{{abstract}}

\\keywords{{{keywords}}}

\\maketitle

{body}

\\begin{{thebibliography}}{{99}}
{ref_items}
\\end{{thebibliography}}

\\end{{document}}
"""


def _fill_elsevier(title, authors, sections, sections_by_type, image_filenames):
    abstract = _escape_latex(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", "")))
    keywords = _strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", ""))
    acknowledgments = _escape_latex(_strip_latex_wrappers(sections_by_type.get("acknowledgments", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    kw_formatted = _format_keywords_elsevier(keywords) if keywords else ""
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    ref_items = reference_agent.process_references(references) if references else ""
    safe_title = _escape_latex(title)
    safe_authors = _escape_latex(authors.split('\n')[0]) if authors else "Author Name"

    ack_block = ""
    if acknowledgments:
        ack_block = f"""
\\section*{{Acknowledgements}}
{acknowledgments}
"""

    return f"""\\documentclass[preprint,12pt]{{elsarticle}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath,amssymb}}
\\usepackage{{booktabs}}
\\usepackage{{hyperref}}
\\usepackage{{lineno}}

\\journal{{Journal Name}}

\\begin{{document}}

\\begin{{frontmatter}}

\\title{{{safe_title}}}

\\author{{{safe_authors}}}

\\begin{{abstract}}
{abstract}
\\end{{abstract}}

\\begin{{keyword}}
{kw_formatted}
\\end{{keyword}}

\\end{{frontmatter}}

\\linenumbers

{body}

{ack_block}

\\begin{{thebibliography}}{{99}}
{ref_items}
\\end{{thebibliography}}

\\end{{document}}
"""


def _fill_nature(title, authors, sections, sections_by_type, image_filenames):
    abstract = _escape_latex(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", "")))
    acknowledgments = _escape_latex(_strip_latex_wrappers(sections_by_type.get("acknowledgments", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms, starred=True)
    ref_items = reference_agent.process_references(references) if references else ""
    safe_title = _escape_latex(title)
    safe_authors = _escape_latex(authors.split('\n')[0]) if authors else "Author Name"

    ack_block = ""
    if acknowledgments:
        ack_block = f"""
\\section*{{Acknowledgements}}
{acknowledgments}
"""

    return f"""\\documentclass[12pt]{{article}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath,amssymb}}
\\usepackage{{booktabs}}
\\usepackage{{hyperref}}
\\usepackage{{natbib}}
\\usepackage{{geometry}}

\\geometry{{margin=1in}}
\\linespread{{1.6}}

\\begin{{document}}

\\title{{{safe_title}}}
\\author{{{safe_authors}}}
\\date{{}}
\\maketitle

\\begin{{abstract}}
{abstract}
\\end{{abstract}}

{body}

{ack_block}

\\begin{{thebibliography}}{{99}}
{ref_items}
\\end{{thebibliography}}

\\end{{document}}
"""
