"""Template filler — programmatic LaTeX code generation by copy-pasting content into templates.

Core filling is instant (no AI). Optional AI-enhance for specific sections via Ollama.
"""

import re
import logging
from typing import Optional
from app.core import settings
from app.ai.ollama_provider import OllamaProvider
from app.agents.reference_agent import reference_agent
from app.agents.table_agent import table_agent, table_label_key
from app.agents.figure_agent import figure_agent, figure_label_key
from app.agents.equation_agent import equation_agent, equation_label_key
from app.agents.algorithm_agent import algorithm_agent
from app.latex.citation_generator import citation_generator

logger = logging.getLogger(__name__)


def _escape_latex(text: str) -> str:
    """Escape special LaTeX characters in user content.
    
    Carefully avoids double-escaping and preserves intentional LaTeX commands.
    Converts double newlines to LaTeX paragraph breaks.
    """
    if not text:
        return ""
    
    # Convert markdown headers to bold text to avoid LaTeX # macro errors
    text = re.sub(r'(?m)^#{1,6}\s+(.*?)$', r'\\textbf{\1}', text)

    # Fix AI hallucinating mixed LaTeX/Markdown bold (e.g. \textbf{Text**)
    text = re.sub(r'\\textbf\{([^}]*?)\*\*', r'\\textbf{\1}', text)
    
    # Convert standard markdown bold to LaTeX
    text = re.sub(r'\*\*(.*?)\*\*', r'\\textbf{\1}', text)
        
    math_blocks = []
    
    def math_repl(match):
        math_blocks.append(match.group(0))
        return f"MATHBLOCKID{len(math_blocks)-1}END"

    # Match block math $$...$$
    text = re.sub(r'\$\$.*?\$\$', math_repl, text, flags=re.DOTALL)
    # Match inline math $...$ that doesn't cross paragraph boundaries
    text = re.sub(r'\$[^$]*?\$', math_repl, text)

    result = []
    i = 0
    stack_count = 0
    while i < len(text):
        ch = text[i]
        if ch == '\\':
            # Check if this is already a LaTeX command
            if i + 1 < len(text):
                next_char = text[i+1]
                if next_char.isalpha() or next_char in ['%', '&', '$', '#', '_', '{', '}']:
                    # Looks like a LaTeX command, preserve it
                    result.append(ch)
                    result.append(next_char)
                    i += 2
                    continue
                else:
                    result.append(r'\textbackslash{}')
            else:
                result.append(r'\textbackslash{}')
        elif ch == '{':
            stack_count += 1
            result.append(ch)
        elif ch == '}':
            if stack_count > 0:
                stack_count -= 1
                result.append(ch)
            else:
                result.append(r'\}')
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
    
    if stack_count > 0:
        result.append('}' * stack_count)
        
    escaped = ''.join(result)
    
    # Restore math blocks
    for idx, block in enumerate(math_blocks):
        escaped = escaped.replace(f"MATHBLOCKID{idx}END", block)
        
    # Normalize paragraph breaks: double newlines → LaTeX paragraph break
    escaped = re.sub(r'\n{3,}', '\n\n', escaped)
    
    return escaped


_TEMPLATE_BOILERPLATE_MARKERS = (
    "template text",
    "please ensure that all template",
    "prior to submission to the conference",
    "failure to remove the template text",
    "guidance text for composing and formatting",
    "sample text only",
    "instructions for authors",
    "this template provides authors",
    "do not use it for the final",
    "delete this text and replace",
    "remove this text before submission",
)

# A second, HIGH-CONFIDENCE tier: phrases distinctive enough on their own
# (a single hit, not two) that no real paper would ever contain them --
# these are IEEE's own "Basic format for X:" reference-style walkthrough
# (periodicals/reports/handbooks/books/journals/conferences/patents/
# theses/standards/datasets/code), which ships as literal boilerplate
# text INSIDE many official IEEE template files, each with its own small
# \begin{thebibliography}...\end{thebibliography} of FAKE example
# citations (bib1, bib2, ...). Unlike the generic markers above, this
# text has no ambiguity that would warrant a 2-hit bar.
_HIGH_CONFIDENCE_BOILERPLATE_MARKERS = (
    "basic format for periodicals",
    "basic format for reports",
    "basic format for handbooks",
    "basic format for books",
    "basic format for journals",
    "basic format for papers presented at conferences",
    "basic format for reports and handbooks",
    "basic format for computer programs",
    "basic format for patents",
    "basic format for theses",
    "basic format for the most common types of unpublished",
    "basic formats for standards",
    "basic format for datasets",
    "basic format for code",
    "iso recommends that capitalization",
)


def _strip_template_boilerplate(text: str) -> str:
    """Drop paragraphs that are a publisher's OWN leftover template
    instructions (e.g. IEEE's well-known "template text... must be removed
    prior to submission" reminder, or its "Basic format for periodicals:"
    reference-style walkthrough) rather than the author's real content.

    This shows up when a source draft was built on top of the raw
    template without deleting that reminder text -- it's plain prose, so
    nothing else in the pipeline (equation/figure detection, the
    Validation Gate's counts) has any reason to flag it, and it was
    reaching the final compiled document verbatim. Two or more GENERIC
    marker phrases in the SAME paragraph is a conservative bar deliberately
    set above one: a single generic phrase like "template text" could
    theoretically appear in a legitimate paper (one that happens to be
    about LaTeX templates), but real publisher boilerplate reliably packs
    several of these phrases into one reminder paragraph at once. The
    HIGH-CONFIDENCE markers need only one hit, since they're specific
    enough that a real paper containing one would be indistinguishable
    from a coincidence not worth protecting against.
    """
    if not text:
        return text
    paragraphs = re.split(r'\n{2,}', text)
    kept = []
    for para in paragraphs:
        lower = para.lower()
        if any(marker in lower for marker in _HIGH_CONFIDENCE_BOILERPLATE_MARKERS):
            continue
        hits = sum(1 for marker in _TEMPLATE_BOILERPLATE_MARKERS if marker in lower)
        if hits >= 2:
            continue
        kept.append(para)
    return "\n\n".join(kept)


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

    # Remove \begin{abstract} and \end{abstract} (prevent double wrapping)
    text = re.sub(r'\\begin\{abstract\}', '', text)
    text = re.sub(r'\\end\{abstract\}', '', text)

    # Remove keywords environments (prevent double wrapping)
    text = re.sub(r'\\begin\{keywords\}', '', text)
    text = re.sub(r'\\end\{keywords\}', '', text)
    text = re.sub(r'\\begin\{IEEEkeywords\}', '', text)
    text = re.sub(r'\\end\{IEEEkeywords\}', '', text)

    # Remove \section{...} tags that the AI hallucinates, as we inject our own
    text = re.sub(r'\\section\{[^\}]*\}', '', text)

    text = _strip_template_boilerplate(text)

    # Strip any leading/trailing whitespace that might be left over
    return text.strip()


def _strip_float_environments(text: str) -> str:
    """Remove table/figure/tabular environments from front-matter content
    (abstract, keywords) where they should never legitimately appear.

    A small/hallucinating model occasionally emits one anyway when asked to
    reformat the abstract. An unbalanced or misplaced float environment there
    is uniquely dangerous: many document classes wrap the abstract in their
    own internal environment (e.g. "PrelimsAbstract"), and a stray
    \\end{tabular} landing inside it makes LaTeX think that's what closes the
    class's wrapper — cascading into dozens of "Missing \\cr"/"Extra }"
    errors far from the actual cause.
    """
    if not text:
        return text
    for env in ("table", "table*", "tabular", "tabular*", "figure", "figure*"):
        text = re.sub(rf'\\begin\{{{env}\}}.*?\\end\{{{env}\}}', '', text, flags=re.DOTALL)
        text = re.sub(rf'\\begin\{{{env}\}}(\[[^\]]*\])?', '', text)
        text = re.sub(rf'\\end\{{{env}\}}', '', text)
    return text.strip()


def _make_label(heading: str) -> str:
    """Create a LaTeX label from a heading."""
    label = re.sub(r"[^a-z0-9]+", "_", heading.lower().strip())
    return label.strip("_")


def _first_top_level_section(text: str) -> int:
    """Index at which the template's dummy body may safely be cut.

    Two traps, both hit by IEEEtran's front matter:

        \\ifCLASSOPTIONcompsoc
        \\IEEEraisesectionheading{\\section{Introduction}\\label{...}}
        \\else
        \\section{Introduction}\\label{...}
        \\fi

    1) The FIRST \\section{ sits inside \\IEEEraisesectionheading{...}.
       Cutting there strips that command's closing brace, and the paper
       ends up inside a heading-raise box that typesets nothing.
    2) The next \\section{ is inside the \\else branch. Cutting THERE puts
       the whole paper in a branch that compsoc mode never executes --
       also producing an empty document, just by a different route.

    So a usable cut point must be at brace depth 0 AND outside any
    conditional. When the first top-level \\section is inside one, the cut
    moves back to the START of the outermost enclosing \\if, removing the
    conditional whole -- the generated body supplies its own headings, so
    nothing is lost and nothing is left dangling.
    """
    depth = 0
    if_stack: list[int] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '\\':
            if text.startswith('\\newif', i):
                i += 6
                continue
            if text.startswith('\\fi', i) and not re.match(r'\\fi[a-zA-Z@]', text[i:]):
                if if_stack:
                    if_stack.pop()
                i += 3
                continue
            if re.match(r'\\if[a-zA-Z@]*', text[i:]):
                if_stack.append(i)
                i += 3
                continue
            if depth == 0 and re.match(r'\\section\*?\{', text[i:]):
                # Inside a conditional -> back up to the outermost \if so
                # the whole construct is replaced rather than one branch.
                return if_stack[0] if if_stack else i
            i += 2  # skip the escaped/command character
            continue
        if ch == '%':
            nl = text.find('\n', i)
            if nl == -1:
                break
            i = nl + 1
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        i += 1
    return -1


def _is_typesettable_position(text: str, pos: int) -> bool:
    """True if `pos` sits at brace depth 0 and outside any \\if...\\fi.

    Content at brace depth > 0 belongs to some command's argument, and
    content inside a conditional may never execute -- in either case LaTeX
    silently typesets nothing rather than reporting an error.
    """
    depth = 0
    cond = 0
    i = 0
    while i < min(pos, len(text)):
        ch = text[i]
        if ch == '\\':
            if text.startswith('\\newif', i):
                i += 6
                continue
            if text.startswith('\\fi', i) and not re.match(r'\\fi[a-zA-Z@]', text[i:]):
                cond = max(0, cond - 1)
                i += 3
                continue
            if re.match(r'\\if[a-zA-Z@]*', text[i:]):
                cond += 1
                i += 3
                continue
            i += 2
            continue
        if ch == '%':
            nl = text.find('\n', i)
            if nl == -1:
                break
            i = nl + 1
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        i += 1
    return depth <= 0 and cond == 0


def _balance_braces(text: str) -> str:
    """Auto-fix unbalanced curly braces in AI-generated LaTeX so a single
    dangling '{' or stray extra '}' can't derail the surrounding
    document's own group nesting.

    Two distinct failure modes, both real: an AI model's token limit can
    leave a \\textbf{... truncated mid-argument (too FEW closes) -- left
    alone, a fatal "File ended while scanning use of \\textbf" at EOF.
    Separately, a malformed/hallucinated nested command can leave a
    stray, unmatched '}' with no corresponding '{' (too MANY closes) --
    subtler and often worse, since a stray extra '}' prematurely closes
    whatever group happens to be open OUTSIDE this section's own content
    at that point in the document (the class file's own
    \\AddToHook{begindocument}{...} setup, an enclosing \\author{}, etc.)
    -- from there, every brace in the REST of the document is off by one,
    which is exactly the class of bug behind a confusing "File ended
    while scanning use of \\AddToHook" error that has nothing to do with
    \\AddToHook itself. The previous version only handled the first case
    (via a plain depth counter that silently ignored, rather than fixed,
    a stray close); this rebuilds the text so a stray '}' is escaped into
    a safe literal character instead of being let through as a real,
    prematurely-closing brace. Escaped braces (\\{, \\}) don't count
    towards depth either way.
    """
    out = []
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == '\\' and i + 1 < len(text):
            out.append(text[i:i + 2])
            i += 2
            continue
        if ch == '{':
            depth += 1
            out.append(ch)
        elif ch == '}':
            if depth > 0:
                depth -= 1
                out.append(ch)
            else:
                out.append('\\}')
        else:
            out.append(ch)
        i += 1
    if depth > 0:
        out.append('}' * depth)
    return ''.join(out)


# Strict Roman numeral pattern (1-3999, well-formed only) — IEEE-style papers
# conventionally number tables "TABLE I", "TABLE II", etc. instead of digits.
_ROMAN_NUMERAL_RE = r"M{0,4}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"


def _roman_to_int(s: str) -> Optional[int]:
    """Convert a Roman numeral string to an int, or None if invalid/empty."""
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    s = s.upper()
    if not s or not all(c in values for c in s):
        return None
    total = 0
    prev = 0
    for ch in reversed(s):
        val = values[ch]
        total = total - val if val < prev else total + val
        prev = max(prev, val)
    return total


def _split_flattened_author_blob(text: str) -> list:
    """Undo a common PDF-extraction artifact: a multi-author block whose
    original layout used per-author superscript affiliation markers
    (Name1 Role1 Dept1 Institution1 Email1 Name2 Role2 ...) can collapse
    into ONE flat run of text during extraction, with the markers
    surviving as plain inline digits and all line breaks lost. Both
    author-block parsers below assume one field per line
    (raw_authors.split('\\n')); when that assumption fails, the entire
    blob gets misclassified as a single "affiliation" (it matches
    department/university keywords) and dumped verbatim into \\author{},
    unreadable.

    Splits on marker VALUE CHANGES, not just marker presence -- a plain
    "digit followed by two capitalized words" pattern can't distinguish a
    genuine new-author boundary ("...gmail.com1 Soumya Patil2") from the
    syntactically identical name-to-role boundary WITHIN one author's own
    fields ("Tiwari1 UG Student1"), since consecutive markers sharing the
    same digit are just more fields of the same author.

    Returns a list with the original text as its only element if fewer
    than two markers are found (nothing to split, or a different flattening
    style this doesn't recognize) -- callers should treat a length-1 result
    as "leave it alone", not attempt further processing.
    """
    markers = list(re.finditer(r'(?<=[a-zA-Z.])(\d)(?=\s|$)', text))
    if len(markers) < 2:
        return [text]

    segments = []
    prev_end = 0
    for m in markers:
        segments.append((m.group(1), text[prev_end:m.end()]))
        prev_end = m.end()
    trailing = text[prev_end:].strip()

    groups = []
    current_digit = None
    current_parts = []
    for digit, seg in segments:
        if digit != current_digit and current_parts:
            groups.append("".join(current_parts).strip())
            current_parts = []
        current_digit = digit
        current_parts.append(seg)
    if current_parts:
        groups.append("".join(current_parts).strip())

    if trailing and groups:
        groups[-1] = (groups[-1] + " " + trailing).strip()

    return groups if len(groups) > 1 else [text]


def _split_name_and_rest(chunk: str) -> tuple:
    """Given one author's flattened chunk (name+role+dept+institution+
    email, with leftover single-digit affiliation markers throughout),
    split into (name, rest) and strip the now-meaningless digit markers
    from the rest for readability."""
    m = re.match(r"^([A-Z][a-zA-Z.'-]*(?:\s+[A-Z][a-zA-Z.'-]*)*)(\d)", chunk)
    if not m:
        return chunk.strip(), ""
    name = m.group(1).strip()
    rest = chunk[m.end():].strip()
    rest = re.sub(r"(?<=[a-zA-Z.])(\d)(?=\s|$)", '', rest)
    return name, rest.strip(" .")


def _parse_authors_for_ieee(raw_authors: str, sections: list = None, author_elements: list = None) -> str:
    """Parse raw authors block into IEEE author block format."""
    
    # If the user or AI provided raw LaTeX author block, use it directly
    if "\\IEEEauthorblockN" in raw_authors:
        return raw_authors
        
    names = []
    affiliations = []
    emails = []
    orcids = []
    
    # Check if the user manually edited the authors string in the UI
    user_edited_authors = False
    if author_elements:
        original_authors = "\n".join(el.get("content", "").strip() for el in author_elements if el.get("content", "").strip())
        if raw_authors.strip() != original_authors.strip():
            user_edited_authors = True

    # Try to extract from structured author_elements first if available and NOT manually edited
    if author_elements and not user_edited_authors:
        for el in author_elements:
            t = el.get("type", "").lower()
            content = el.get("content", "").strip()
            if t == "name":
                names.append(content)
            elif t == "affiliation":
                affiliations.append(content)
            elif t == "email":
                emails.append(content)
            elif t == "orcid":
                orcids.append(content)
    # Fallback to legacy section extraction if they exist
    elif sections and not user_edited_authors:
        for sec in sections:
            type_lower = sec.get("type", "").lower()
            if type_lower in ["author", "name"]:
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

    # A flattened multi-author blob (see _split_flattened_author_blob) has
    # no useful line structure for the per-line classifier below to work
    # with at all -- handle it directly instead of feeding it in and
    # getting the whole thing misclassified as one giant "affiliation".
    flattened_groups = _split_flattened_author_blob(raw_authors.strip())
    if len(flattened_groups) > 1:
        author_blocks = []
        for chunk in flattened_groups:
            name, rest = _split_name_and_rest(chunk)
            block = f"\\IEEEauthorblockN{{{_escape_latex(name)}}}"
            if rest:
                block += f"\n\\IEEEauthorblockA{{\\textit{{{_escape_latex(rest)}}}}}"
            author_blocks.append(block)
        return "\n\\and\n".join(author_blocks)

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


def _parse_authors_generic(raw_authors: str, sections: list = None, author_elements: list = None) -> str:
    """Parse authors for generic templates like Springer sn-jnl."""
    # If the user or AI provided raw LaTeX author block, use it directly
    if "\\author" in raw_authors:
        sanitized = re.sub(r'^[^\\]*\\author', r'\\author', raw_authors, flags=re.MULTILINE)
        sanitized = re.sub(r'\n\s*\n', '\n', sanitized) # Prevent Paragraph ended before \author was complete
        return sanitized
        
    names = []
    affiliations = []
    emails = []
    
    # Check if the user manually edited the authors string in the UI
    user_edited_authors = False
    if author_elements:
        original_authors = "\n".join(el.get("content", "").strip() for el in author_elements if el.get("content", "").strip())
        if raw_authors.strip() != original_authors.strip():
            user_edited_authors = True

    if author_elements and not user_edited_authors:
        for el in author_elements:
            t = el.get("type", "").lower()
            content = el.get("content", "").strip()
            if t == "name":
                names.append(content)
            elif t == "affiliation":
                affiliations.append(content)
            elif t == "email":
                emails.append(content)
    elif sections and not user_edited_authors:
        for sec in sections:
            type_lower = sec.get("type", "").lower()
            if type_lower in ["author", "name"]:
                names.append(sec.get("content", "").strip())
            elif type_lower == "affiliation":
                affiliations.append(sec.get("content", "").strip())
            elif type_lower == "email":
                emails.append(sec.get("content", "").strip())
                
    if not names:
        if not raw_authors:
            return "\\author{Author Name}"
        # A flattened multi-author blob (see _split_flattened_author_blob)
        # otherwise falls straight through to raw_authors.split('\n')[0] --
        # when the whole block is genuinely one line (no embedded
        # newlines), that "first line" IS the entire blob, dumped
        # unreadable into a single \author{...} with no separation between
        # authors at all.
        flattened_groups = _split_flattened_author_blob(raw_authors.strip())
        if len(flattened_groups) > 1:
            entries = []
            for chunk in flattened_groups:
                name, rest = _split_name_and_rest(chunk)
                entry = _escape_latex(name)
                if rest:
                    entry += f" \\\\ \\textit{{{_escape_latex(rest)}}}"
                entries.append(entry)
            return "\\author{" + " \\and ".join(entries) + "}"
        safe_authors = _escape_latex(raw_authors.split('\n')[0])
        return f"\\author{{{safe_authors}}}"

    author_blocks = []
    for i, name in enumerate(names):
        safe_name = _escape_latex(name)
        author_blocks.append(f"\\author*[{i+1}]{{\\fnm{{{safe_name}}}}}")
        if i < len(emails):
            author_blocks.append(f"\\email{{{_escape_latex(emails[i])}}}")
        if i < len(affiliations):
            author_blocks.append(f"\\affil[{i+1}]{{\\orgname{{{_escape_latex(affiliations[i])}}}}}")

    return "\n".join(author_blocks).replace('\n\n', '\n')


def _parse_authors_standard(raw_authors: str, sections: list = None, author_elements: list = None) -> str:
    """Parse authors for standard LaTeX templates (ACM, Elsevier, Nature)."""
    if "\\author" in raw_authors:
        sanitized = re.sub(r'^[^\\]*\\author', r'\\author', raw_authors, flags=re.MULTILINE)
        sanitized = re.sub(r'\n\s*\n', '\n', sanitized) # Prevent Paragraph ended before \author was complete
        return sanitized
        
    names = []
    
    user_edited_authors = False
    if author_elements:
        original_authors = "\n".join(el.get("content", "").strip() for el in author_elements if el.get("content", "").strip())
        if raw_authors.strip() != original_authors.strip():
            user_edited_authors = True

    if author_elements and not user_edited_authors:
        for el in author_elements:
            t = el.get("type", "").lower()
            if t == "name":
                names.append(el.get("content", "").strip())
    elif sections and not user_edited_authors:
        for sec in sections:
            type_lower = sec.get("type", "").lower()
            if type_lower in ["author", "name"]:
                names.append(sec.get("content", "").strip())
                
    if not names:
        lines = [l.strip() for l in raw_authors.strip().split('\n') if l.strip()]
        for line in lines:
            if not re.search(r'department|email|university|orcid', line, re.IGNORECASE):
                names.append(line)
                
    if not names:
        names = ["Author Name"]
        
    safe_names = " \\and ".join(_escape_latex(n) for n in names)
    return f"\\author{{{safe_names}}}"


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
    author_elements = classified.get("author_elements", [])

    # Build sections lookup. First-non-empty-wins: if two sections ever share
    # a type (e.g. a duplicate/misdetected "abstract"), a later empty one
    # must never silently clobber a real, already-populated one.
    sections_by_type = {}
    for sec in sections:
        t = sec["type"]
        existing = sections_by_type.get(t)
        if existing is None or not (existing.get("content") or "").strip():
            sections_by_type[t] = sec

    # Inject structural metadata into sections_by_type so templates can access them
    sections_by_type["tables"] = classified.get("tables", [])
    sections_by_type["figures"] = classified.get("figures", [])
    sections_by_type["equations"] = classified.get("equations", [])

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

    # If the provided custom template code is exactly the same as the built-in dummy code,
    # fallback to the highly robust python template generators instead of the naive string replacer.
    if custom_template_code and custom_template_code.strip() == template_code.strip():
        custom_template_code = None

    if custom_template_code:
        if "{{TITLE}}" in custom_template_code:
            return _fill_with_placeholders(
                custom_template_code, title, authors, sections, sections_by_type, image_filenames, template_type, author_elements
            )
        else:
            return _fill_custom_template_naive(
                custom_template_code, title, authors, sections, sections_by_type, image_filenames, author_elements
            )

    if template_code and "{{TITLE}}" in template_code:
        return _fill_with_placeholders(
            template_code, title, authors, sections, sections_by_type, image_filenames, template_type, author_elements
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
    return filler(title, authors, sections, sections_by_type, image_filenames, author_elements)


def _fill_custom_template_naive(
    template_code: str,
    title: str,
    authors: str,
    sections: list,
    sections_by_type: dict,
    image_filenames: list[str] | None,
    author_elements: list = None,
) -> str:
    """Fallback naive substitution for custom templates lacking placeholders.
    Finds the \\begin{document}...\\end{document} and replaces contents, and manually swaps out \\title and \\author if present.
    """
    from app.agents.reference_agent import reference_agent
    
    safe_title = _escape_latex(title)
    # Generic author block
    author_block = _parse_authors_generic(authors, sections, author_elements)

    abstract_raw = sections_by_type.get("abstract", {}).get("content", "")
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(abstract_raw)))

    keywords_raw = sections_by_type.get("keywords", {}).get("content", "")
    keywords = _escape_latex(_strip_float_environments(_strip_latex_wrappers(keywords_raw)))

    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    
    references_raw = sections_by_type.get("references", {}).get("content", "")
    ref_items = reference_agent.process_references(references_raw) if references_raw else ""
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))

    # Try to smartly replace content while preserving the custom template's layout
    doc_match = re.search(r'(.*?\\begin\{document\})(.*?)(\\end\{document\}.*)', template_code, re.DOTALL)
    
    if doc_match:
        preamble = doc_match.group(1)
        original_body = doc_match.group(2)
        postamble = doc_match.group(3)
        
        # 1. Inject Title and Authors before \begin{document} to safely override defaults
        if safe_title.strip().startswith("\\title{"):
            title_injection = safe_title
        else:
            title_injection = f"\\title{{{safe_title}}}"
            
        natbib_fix = (
            "\\makeatletter\n"
            "\\@ifpackageloaded{natbib}{\\setcitestyle{numbers}}{}\n"
            "\\makeatother\n"
        )
        preamble = preamble.replace("\\begin{document}", f"{natbib_fix}\n{title_injection}\n{author_block}\n\\begin{{document}}")
        
        # Helper to completely remove a macro and its arguments (handling nested braces)
        def _remove_macro(text: str, macro_name: str) -> str:
            pattern = re.compile(r'\\' + macro_name + r'(?![a-zA-Z])')
            result = []
            i = 0
            while i < len(text):
                match = pattern.match(text, i)
                if match:
                    i = match.end()
                    while i < len(text) and text[i] in ' \t\n\r': i += 1
                    if i < len(text) and text[i] == '[':
                        b_stack = 1
                        i += 1
                        while i < len(text) and b_stack > 0:
                            if text[i] == '[': b_stack += 1
                            elif text[i] == ']': b_stack -= 1
                            elif text[i] == '\\' and i+1 < len(text): i += 1
                            i += 1
                    while i < len(text) and text[i] in ' \t\n\r': i += 1
                    if i < len(text) and text[i] == '{':
                        b_stack = 1
                        i += 1
                        while i < len(text) and b_stack > 0:
                            if text[i] == '{': b_stack += 1
                            elif text[i] == '}': b_stack -= 1
                            elif text[i] == '\\' and i+1 < len(text): i += 1
                            i += 1
                    continue
                result.append(text[i])
                i += 1
            return "".join(result)

        # Strip dummy title/author from template body to prevent overriding our injected preamble ones
        original_body = _remove_macro(original_body, 'title')
        original_body = _remove_macro(original_body, 'author')
        original_body = _remove_macro(original_body, 'date')

        # 2. Replace Abstract securely
        if abstract:
            abstract_pattern = r'\\begin\{abstract\}(.*?)\\end\{abstract\}'
            if re.search(abstract_pattern, original_body, re.DOTALL):
                original_body = re.sub(abstract_pattern, lambda _: f"\\begin{{abstract}}\n{abstract}\n\\end{{abstract}}", original_body, flags=re.DOTALL)
            else:
                # If no abstract environment, try injecting after maketitle
                original_body = re.sub(r'(\\maketitle)', lambda m: f"{m.group(1)}\n\\begin{{abstract}}\n{abstract}\n\\end{{abstract}}\n", original_body)

        # 3. Replace Keywords securely
        if keywords:
            kw_pattern = r'\\begin\{keywords\}(.*?)\\end\{keywords\}'
            if re.search(kw_pattern, original_body, re.DOTALL):
                original_body = re.sub(kw_pattern, lambda _: f"\\begin{{keywords}}\n{keywords}\n\\end{{keywords}}", original_body, flags=re.DOTALL)
            elif re.search(r'\\begin\{IEEEkeywords\}(.*?)\\end\{IEEEkeywords\}', original_body, re.DOTALL):
                original_body = re.sub(r'\\begin\{IEEEkeywords\}(.*?)\\end\{IEEEkeywords\}', lambda _: f"\\begin{{IEEEkeywords}}\n{keywords}\n\\end{{IEEEkeywords}}", original_body, flags=re.DOTALL)
                
        # 4. Replace Body text (from first section to bibliography).
        # The starting \section{ MUST be one at brace depth 0. Searching for
        # the first \section{ anywhere matched the one NESTED inside
        # IEEEtran's own front matter:
        #     \ifCLASSOPTIONcompsoc
        #     \IEEEraisesectionheading{\section{Introduction}\label{...}}
        #     \else
        # Splicing from there deleted that command's closing brace (plus the
        # \else and \fi), so the generated paper ended up INSIDE
        # \IEEEraisesectionheading{...} -- a heading-raise box that typesets
        # nothing. The compile then "succeeded" with no error but produced
        # "No pages of output"/"document is empty" and no PDF at all.
        start_idx = _first_top_level_section(original_body)
        bib_match = re.search(r'\\begin\{thebibliography\}|\\bibliographystyle\{|\\bibliography\{', original_body)
        end_idx = bib_match.start() if bib_match else len(original_body)

        if start_idx != -1 and start_idx < end_idx:
            # Any \fi whose matching \if sat BEFORE the cut (IEEEtran's
            # \ifCLASSOPTIONcompsoc wrapper is exactly this) has to be put
            # back, or the surviving conditional runs to end of file.
            removed = original_body[start_idx:end_idx]
            opened = len(re.findall(r'\\if[a-zA-Z@]+', removed))
            closed = len(re.findall(r'\\fi(?![a-zA-Z@])', removed))
            trailing = "\n" + "\n".join(["\\fi"] * (closed - opened)) if closed > opened else ""
            candidate = original_body[:start_idx] + "\n" + body + "\n" + trailing + original_body[end_idx:]

            # Safety net for ANY template shape, not just the ones already
            # understood: confirm the spliced body actually lands somewhere
            # LaTeX will typeset it. If it ended up nested inside a command
            # argument or a conditional branch, the document compiles
            # "successfully" and silently emits zero pages -- the failure
            # mode that produced "did not produce main.xdv; this may mean
            # that your document is empty" with no error to point at.
            if _is_typesettable_position(candidate, start_idx):
                original_body = candidate
            else:
                logger.warning(
                    "Template body splice landed in a non-typesetting position; "
                    "appending body before the bibliography instead."
                )
                original_body = original_body[:end_idx] + "\n" + body + "\n" + original_body[end_idx:]
        else:
            # Fallback if no sections found, just append before end
            original_body += "\n" + body + "\n"
            
        # 5. Replace Bibliography securely. A raw (non-placeholder) template
        # can ship with its OWN example \begin{thebibliography}...
        # \end{thebibliography} blocks as part of a publisher's reference-
        # style guidance -- e.g. IEEE's "Basic format for periodicals:" /
        # "Basic format for reports:" / ... walkthrough, which itself
        # contains a dozen small EXAMPLE bibliography blocks with fake
        # bib1/bib2/... entries, positioned right where this template
        # expects the real \begin{thebibliography} to go. A plain re.sub on
        # this pattern (as this used to be) replaces EVERY one of those
        # blocks with the real references (duplicating them many times
        # over), or -- when ref_items is empty, e.g. because reference
        # extraction/classification didn't find a references section for
        # this document -- leaves ALL of that guidance, fake example
        # citations included, verbatim in the final compiled document
        # (confirmed directly: a real document's compiled bibliography
        # consisted entirely of IEEE's own bib1-bib36 walkthrough examples,
        # with none of the paper's actual [1]-[20] references present).
        # Collapsing the ENTIRE span from the FIRST \begin{thebibliography}
        # through the LAST \end{thebibliography} into one clean block --
        # real content, or removed outright if there's nothing real to
        # insert -- handles both a single legitimate bibliography (the
        # common case; first and last match are the same block, so this is
        # a no-op change in behavior for it) and this multi-block guidance
        # pattern uniformly, since any guidance text interspersed BETWEEN
        # those blocks sits inside that same span too.
        first_bib_begin = re.search(r'\\begin\{thebibliography\}', original_body)
        last_bib_end = None
        for last_bib_end in re.finditer(r'\\end\{thebibliography\}', original_body):
            pass

        if first_bib_begin and last_bib_end:
            span_start, span_end = first_bib_begin.start(), last_bib_end.end()
            if ref_items:
                bib_wrapper = f"\\begin{{thebibliography}}{{10}}\n{ref_items}\n\\end{{thebibliography}}"
                original_body = original_body[:span_start] + bib_wrapper + original_body[span_end:]
            else:
                original_body = original_body[:span_start] + original_body[span_end:]
        elif ref_items:
            bib_wrapper = f"\\begin{{thebibliography}}{{10}}\n{ref_items}\n\\end{{thebibliography}}"
            original_body += f"\n{bib_wrapper}\n"

        # Catch any leftover publisher reference-style guidance that sits
        # OUTSIDE the bibliography span collapsed above (e.g. a stray
        # explanatory paragraph before the first \begin{thebibliography}),
        # plus any other known template reminder text, anywhere in the body.
        original_body = _strip_template_boilerplate(original_body)
                
        return preamble + "\n" + original_body + postamble
        
    return template_code


def _replace_placeholder(text: str, name: str, value: str) -> str:
    """Substitute a {{NAME}} placeholder, tolerant of whitespace and case
    variation inside the braces (e.g. "{{ References }}", "{{references}}").

    A plain .replace("{{REFERENCES}}", value) silently no-ops -- no error,
    nothing -- the instant a user's hand-written custom template spells a
    placeholder even slightly differently, which is common: {{PLACEHOLDER}}
    isn't a standard LaTeX convention, so nothing stops someone typing
    "{{ REFERENCES }}" or "{{References}}" instead. The value (ref_items,
    body, etc. -- all correctly computed) then never appears ANYWHERE in
    the output, indistinguishable from genuine content loss. Uses a lambda
    as the re.sub replacement, not a raw string -- value is LaTeX and
    routinely contains literal backslashes, which re.sub's string-based
    replacement would otherwise misinterpret as backreferences (\\1 etc).
    """
    pattern = re.compile(r'\{\{\s*' + re.escape(name) + r'\s*\}\}', re.IGNORECASE)
    return pattern.sub(lambda _: value, text)


def _fill_with_placeholders(
    template_code: str,
    title: str,
    authors: str,
    sections: list,
    sections_by_type: dict,
    image_filenames: list[str] | None,
    template_type: str = "ieee",
    author_elements: list = None,
) -> str:
    """Fill a template that uses {{PLACEHOLDER}} syntax."""

    safe_title = _escape_latex(title)
    
    if template_type == "ieee":
        author_block = _parse_authors_for_ieee(authors, sections, author_elements)
    else:
        author_block = _parse_authors_generic(authors, sections, author_elements)

    abstract_raw = sections_by_type.get("abstract", {}).get("content", "")
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(abstract_raw)))

    keywords_raw = sections_by_type.get("keywords", {}).get("content", "")
    keywords = _escape_latex(_strip_float_environments(_strip_latex_wrappers(keywords_raw)))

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
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))

    result = template_code
    result = _replace_placeholder(result, "TITLE", safe_title)
    result = _replace_placeholder(result, "AUTHORS", author_block)
    result = _replace_placeholder(result, "ABSTRACT", abstract)
    result = _replace_placeholder(result, "KEYWORDS", keywords)
    result = _replace_placeholder(result, "BODY", body)

    if not ref_items:
        # If no references found, remove the empty bibliography block to prevent "missing \item" LaTeX errors
        result = re.sub(r'\\begin\{thebibliography\}\{.*?\}\s*\{\{\s*REFERENCES\s*\}\}\s*\\end\{thebibliography\}', '', result, flags=re.IGNORECASE)
        result = _replace_placeholder(result, "REFERENCES", "")
    else:
        result = _replace_placeholder(result, "REFERENCES", ref_items)

    return result


def _build_body_sections(sections: list, sections_by_type: dict, image_filenames: list[str] | None, tables: list = None, figures: list = None, equations: list = None, algorithms: list = None, starred: bool = False) -> str:
    """Build the body sections (everything except abstract, keywords, references), interweaving media.
    
    Uses SPATIAL placement: media elements are placed at the end of the section
    whose page_range contains them, NOT based on text references.
    
    Adds SOURCE traceability comments for every element.
    """
    skip_types = {"abstract", "keywords", "references", "acknowledgments", "author", "affiliation", "email", "orcid"}
    body_parts = []
    
    tables = tables or []
    figures = figures or []
    equations = equations or []
    algorithms = algorithms or []
    
    star = "*" if starred else ""
    
    placed_media = set()  # Track placed items to prevent duplicates

    def _get_actual_image_name(f_item):
        # Guard against a missing/empty "id": name.startswith("") is TRUE
        # for every filename, so without this check every figure lacking a
        # real id would match the FIRST entry in image_filenames and all
        # get silently remapped to the SAME uploaded image.
        fid = f_item.get("id")
        if image_filenames and fid:
            for name in image_filenames:
                if name.startswith(fid):
                    f_item["id"] = name.rsplit('.', 1)[0]
                    return f_item
        return f_item

    # Build a list of body sections with their page ranges
    body_sections = []
    for sec in sections:
        if sec["type"] in skip_types:
            continue
        page_range = sec.get("page_range", [])
        body_sections.append((sec, set(page_range) if page_range else set()))

    has_any_pages = any(pages for sec, pages in body_sections)

    # When a page is shared by two sections (e.g. Introduction ends and
    # Methodology begins on the same physical page), page-membership alone
    # can't tell which section a media item on that page belongs to — it
    # would always resolve to whichever section is checked first. Use the
    # section's Y-extent on that page (from page_y_ranges) to pick whichever
    # section's content had actually started, by that vertical position, on
    # that page — i.e. the section actively being read where the media sits.
    def _best_section_for_media(media_page, media_y0) -> Optional[int]:
        candidates = [idx for idx, (sec, pages) in enumerate(body_sections) if media_page in pages]
        if len(candidates) <= 1:
            return candidates[0] if candidates else None
        best_idx, best_y0 = None, None
        for idx in candidates:
            y_range = (body_sections[idx][0].get("page_y_ranges") or {}).get(str(media_page))
            if not y_range:
                continue
            sec_y0 = y_range[0]
            if sec_y0 <= media_y0 and (best_y0 is None or sec_y0 > best_y0):
                best_y0, best_idx = sec_y0, idx
        return best_idx if best_idx is not None else candidates[0]

    def _media_y0(item: dict) -> float:
        bbox = item.get("bbox")
        return bbox[1] if bbox and len(bbox) == 4 else 0

    media_section_idx: dict = {}
    for tbl in tables:
        media_section_idx[table_label_key(tbl)] = _best_section_for_media(tbl.get("page", 0), _media_y0(tbl))
    for fig in figures:
        media_section_idx[figure_label_key(fig)] = _best_section_for_media(fig.get("page", 0), _media_y0(fig))
    for eq in equations:
        media_section_idx[equation_label_key(eq)] = _best_section_for_media(eq.get("page", 0), _media_y0(eq))

    para_global_idx = 0  # Global paragraph counter for traceability
    used_labels: set = set()  # Disambiguate when the same heading appears more than once
    _SECTION_CMD_BY_LEVEL = {1: "section", 2: "subsection", 3: "subsubsection"}

    for sec_idx, (sec, pages) in enumerate(body_sections):
        # Source structure first: a section's own heading text is always used
        # verbatim when present — category (sec["type"]) only supplies a
        # fallback label for the rare section with no heading at all. This is
        # what lets a custom heading like "Prior Work" render as "Prior Work"
        # instead of being silently renamed to the canonical "Related Work".
        raw_heading = (sec.get("heading") or "").strip()
        heading = raw_heading or SECTION_HEADING_MAP.get(sec["type"].lower(), "Section")
        safe_heading = _escape_latex(heading)
        level = sec.get("level") or 1
        cmd = _SECTION_CMD_BY_LEVEL.get(level, "subsubsection")

        label = _make_label(heading)
        if label in used_labels:
            suffix = 2
            while f"{label}_{suffix}" in used_labels:
                suffix += 1
            label = f"{label}_{suffix}"
        used_labels.add(label)
        content_raw = sec.get("content", "")
        content_stripped = _strip_latex_wrappers(content_raw)
        if sec.get("ai_formatted"):
            # Content from the Ollama per-section LaTeX-reconstruction step is
            # trusted as real LaTeX already — running it through the plain-text
            # escaper would mangle \\, &, ~, and \textbf{...} into garbage.
            # Still guard against a command truncated by a token limit.
            content = _balance_braces(content_stripped)
        else:
            content = _escape_latex(content_stripped)

        # SOURCE traceability for section
        body_parts.append(f"% SOURCE: section_{sec['type']}")
        body_parts.append(f"\\{cmd}{star}{{{safe_heading}}}")
        body_parts.append(f"\\label{{sec:{label}}}")

        # Output paragraphs with traceability
        paragraphs = re.split(r'\n{2,}', content)
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            para_global_idx += 1
            body_parts.append(f"% SOURCE: paragraph_{para_global_idx:03d}")

            # 1. Format bullet points
            # If any line in the paragraph starts with a bullet point character, wrap it in itemize
            if re.search(r'^\s*(?:[-*•]|\d+\.)\s+', para, flags=re.MULTILINE):
                lines = para.split('\n')
                list_lines = []
                in_list = False
                for line in lines:
                    line_strip = line.strip()
                    # Check if line starts with bullet marker
                    if re.match(r'^(?:[-*•]|\d+\.)\s+', line_strip):
                        if not in_list:
                            list_lines.append("\\begin{itemize}")
                            in_list = True
                        # Replace bullet marker with \item
                        cleaned_line = re.sub(r'^(?:[-*•]|\d+\.)\s+', '', line_strip)
                        list_lines.append(f"\\item {cleaned_line}")
                    else:
                        if in_list:
                            list_lines.append("\\end{itemize}")
                            in_list = False
                        list_lines.append(line_strip)
                if in_list:
                    list_lines.append("\\end{itemize}")
                para = "\n".join(list_lines)

            # 2. Inline Media Placement — find figure/table mentions in this
            # paragraph and REWRITE them into real \ref{} cross-references
            # (rather than leaving the plain-text mention as-is and placing
            # the figure/table nearby unlinked) before the paragraph is
            # appended, so every figure/table placed this way always has a
            # working \ref{} pointing at it, in the same sentence that
            # mentioned it.
            figs_to_place = []

            def _fig_repl(match):
                fig_num = match.group(1)
                for f_idx, fig in enumerate(figures):
                    fig_id = figure_label_key(fig)
                    if fig_id in placed_media:
                        continue
                    caption = (fig.get("caption") or "").lower()
                    if f"fig. {fig_num}" in caption or f"figure {fig_num}" in caption or str(f_idx + 1) == fig_num:
                        actual_fig = _get_actual_image_name(fig)
                        placed_media.add(fig_id)
                        figs_to_place.append(actual_fig)
                        return f"Figure~\\ref{{fig:{fig_id}}}"
                return match.group(0)  # no matching figure -- leave the mention as plain text

            para = re.sub(r'(?i)(?:fig\.?|figure)\s*(?:~)?\s*(\d+)', _fig_repl, para)

            # Check for table mentions in this paragraph (Arabic or Roman numerals,
            # e.g. "Table 2" or the IEEE-style "TABLE II")
            tbls_to_place = []

            def _tbl_repl(match):
                raw_num = match.group(1)
                if not raw_num:
                    return match.group(0)
                tbl_num_int = int(raw_num) if raw_num.isdigit() else _roman_to_int(raw_num)
                if tbl_num_int is None:
                    return match.group(0)
                for t_idx, tbl in enumerate(tables):
                    tbl_id = table_label_key(tbl)
                    if tbl_id in placed_media:
                        continue
                    caption = (tbl.get("caption") or "")
                    caption_match = re.search(
                        r'(?i)^table\s*(\d+|' + _ROMAN_NUMERAL_RE + r')\b', caption.strip()
                    )
                    caption_num = None
                    if caption_match:
                        cap_raw = caption_match.group(1)
                        caption_num = int(cap_raw) if cap_raw.isdigit() else _roman_to_int(cap_raw)
                    if caption_num == tbl_num_int or (caption_num is None and t_idx + 1 == tbl_num_int):
                        placed_media.add(tbl_id)
                        tbls_to_place.append(tbl)
                        return f"Table~\\ref{{tab:{tbl_id}}}"
                return match.group(0)

            para = re.sub(
                r'(?i)\btable\s*(?:~)?\s*(\d+|' + _ROMAN_NUMERAL_RE + r')\b', _tbl_repl, para
            )

            body_parts.append(para)

            for fig in figs_to_place:
                body_parts.append(f"\n% SOURCE: {figure_label_key(fig)} (inline)")
                body_parts.append(figure_agent.process_all([fig]) + "\n")

            for tbl in tbls_to_place:
                body_parts.append(f"\n% SOURCE: {table_label_key(tbl)} (inline)")
                body_parts.append(table_agent.process_all([tbl]) + "\n")

            # Check for equation mentions in this paragraph
            eq_matches = re.finditer(r'(?i)(?:eq\.?|equation)\s*(?:~)?\s*\(?(\d+)\)?', para)
            for match in eq_matches:
                eq_num = match.group(1)
                for e_idx, eq in enumerate(equations):
                    eq_id = equation_label_key(eq)
                    if eq_id in placed_media:
                        continue
                    eq_text = (eq.get("latex") or "")
                    if f"({eq_num})" in eq_text or str(e_idx + 1) == eq_num:
                        eq_block = equation_agent.process_all([eq])
                        if eq_block:
                            body_parts.append(f"\n% SOURCE: {eq_id} (inline)")
                            body_parts.append(eq_block + "\n")
                        placed_media.add(eq_id)
                        break

        # Spatial media placement (Fallback for unreferenced media)
        is_last_body = (sec_idx == len(body_sections) - 1)

        def _should_place_media(media_list, media_idx, media_page, media_id=None):
            resolved = media_section_idx.get(media_id)
            if resolved is not None:
                return resolved == sec_idx
            if pages and media_page in pages:
                return True
            if not has_any_pages and body_sections:
                # Proportional fallback
                expected_sec = int((media_idx / max(1, len(media_list))) * len(body_sections))
                if sec_idx == expected_sec:
                    return True
            return is_last_body

        # Place tables that belong to this section's pages. No inline
        # textual mention was found for these (that path already handled
        # them above and marked them placed) — so a short reference note
        # is inserted immediately before the block itself, guaranteeing a
        # \ref{} always precedes the table somewhere earlier in the text.
        for t_idx, tbl in enumerate(tables):
            tbl_id = table_label_key(tbl)
            if tbl_id in placed_media:
                continue
            if _should_place_media(tables, t_idx, tbl.get("page", 0), tbl_id):
                body_parts.append(f"\n% SOURCE: {tbl_id}")
                body_parts.append(f"\\noindent See Table~\\ref{{tab:{tbl_id}}}.\n")
                body_parts.append(table_agent.process_all([tbl]) + "\n")
                placed_media.add(tbl_id)

        # Place figures that belong to this section's pages — same
        # preceding-reference-note treatment as tables above.
        for f_idx, fig in enumerate(figures):
            fig_id = figure_label_key(fig)
            if fig_id in placed_media:
                continue
            if _should_place_media(figures, f_idx, fig.get("page", 0), fig_id):
                fig = _get_actual_image_name(fig)
                body_parts.append(f"\n% SOURCE: {fig_id}")
                body_parts.append(f"\\noindent See Figure~\\ref{{fig:{fig_id}}}.\n")
                body_parts.append(figure_agent.process_all([fig]) + "\n")
                placed_media.add(fig_id)

        # Place equations that belong to this section's pages
        for e_idx, eq in enumerate(equations):
            eq_id = equation_label_key(eq)
            if eq_id in placed_media:
                continue
            if _should_place_media(equations, e_idx, eq.get("page", 0), eq_id):
                eq_block = equation_agent.process_all([eq])
                if eq_block:
                    body_parts.append(f"\n% SOURCE: {eq_id}")
                    body_parts.append(eq_block + "\n")
                placed_media.add(eq_id)

        body_parts.append("")

    # Dump any remaining unplaced media at the end of body (before References)
    remaining_tables = [t for t in tables if table_label_key(t) not in placed_media]
    remaining_figures = [f for f in figures if figure_label_key(f) not in placed_media]
    remaining_equations = [e for e in equations if equation_label_key(e) not in placed_media]

    if remaining_tables:
        for t in remaining_tables:
            body_parts.append(f"% SOURCE: {table_label_key(t)}")
            body_parts.append(f"\\noindent See Table~\\ref{{tab:{table_label_key(t)}}}.\n")
        body_parts.append("\n" + table_agent.process_all(remaining_tables))
    if remaining_figures:
        for i, f in enumerate(remaining_figures):
            remaining_figures[i] = _get_actual_image_name(f)
            body_parts.append(f"% SOURCE: {figure_label_key(remaining_figures[i])}")
            body_parts.append(f"\\noindent See Figure~\\ref{{fig:{figure_label_key(remaining_figures[i])}}}.\n")
        body_parts.append("\n" + figure_agent.process_all(remaining_figures))
    if remaining_equations:
        for e in remaining_equations:
            body_parts.append(f"% SOURCE: {equation_label_key(e)}")
        body_parts.append("\n" + equation_agent.process_all(remaining_equations))

    return "\n".join(body_parts)


def _fill_ieee(title, authors, sections, sections_by_type, image_filenames, author_elements=None):
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", ""))))
    keywords = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", ""))))
    references = sections_by_type.get("references", {}).get("content", "")

    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]
    
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    
    author_block = _parse_authors_for_ieee(authors, sections, author_elements)
    ref_items = reference_agent.process_references(references) if references else ""
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))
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


def _fill_springer(title, authors, sections, sections_by_type, image_filenames, author_elements=None):
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", ""))))
    keywords = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", ""))))
    acknowledgments = _escape_latex(_strip_latex_wrappers(sections_by_type.get("acknowledgments", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]
    
    kw_formatted = _format_keywords_springer(keywords) if keywords else ""
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    ref_items = reference_agent.process_references(references) if references else ""
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))
    safe_title = _escape_latex(title)
    author_block = _parse_authors_generic(authors, sections, author_elements)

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

{author_block}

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


def _fill_acm(title, authors, sections, sections_by_type, image_filenames, author_elements=None):
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", ""))))
    keywords = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", ""))))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    ref_items = reference_agent.process_references(references) if references else ""
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))
    safe_title = _escape_latex(title)
    author_block = _parse_authors_standard(authors, sections, author_elements)

    return f"""\\documentclass[sigconf]{{acmart}}

\\begin{{document}}

\\title{{{safe_title}}}

{author_block}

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


def _fill_elsevier(title, authors, sections, sections_by_type, image_filenames, author_elements=None):
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", ""))))
    keywords = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("keywords", {}).get("content", ""))))
    acknowledgments = _escape_latex(_strip_latex_wrappers(sections_by_type.get("acknowledgments", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    kw_formatted = _format_keywords_elsevier(keywords) if keywords else ""
    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms)
    ref_items = reference_agent.process_references(references) if references else ""
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))
    safe_title = _escape_latex(title)
    author_block = _parse_authors_standard(authors, sections, author_elements)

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

{author_block}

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


def _fill_nature(title, authors, sections, sections_by_type, image_filenames, author_elements=None):
    abstract = _escape_latex(_strip_float_environments(_strip_latex_wrappers(sections_by_type.get("abstract", {}).get("content", ""))))
    acknowledgments = _escape_latex(_strip_latex_wrappers(sections_by_type.get("acknowledgments", {}).get("content", "")))
    references = sections_by_type.get("references", {}).get("content", "")
    tables = sections_by_type.get("tables", [])
    figures = sections_by_type.get("figures", [])
    equations = sections_by_type.get("equations", [])
    algorithms = [s for s in sections if s["type"] in ["algorithm", "code block"]]

    body = _build_body_sections(sections, sections_by_type, image_filenames, tables, figures, equations, algorithms, starred=True)
    ref_items = reference_agent.process_references(references) if references else ""
    # Convert numbered inline citation markers ([1], [1,2], [1-3]) in the
    # already-assembled body into real \cite{refN} cross-references to the
    # \bibitem{refN} keys process_references just assigned (1-indexed, in
    # extraction order) -- out-of-range markers are left untouched rather
    # than risk an undefined-reference compile error.
    body = citation_generator.linkify_citations(body, ref_items.count("\\bibitem"))
    safe_title = _escape_latex(title)
    author_block = _parse_authors_standard(authors, sections, author_elements)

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
{author_block}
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
