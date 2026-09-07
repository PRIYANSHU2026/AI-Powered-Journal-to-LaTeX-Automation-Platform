"""CSL (Citation Style Language) bibliography formatting via citeproc-py.

Formats already-extracted, per-reference structured data (title/authors/
year/journal/DOI) into a properly styled bibliography entry for a chosen
journal citation style (IEEE, APA, Nature, ...), using the same open CSL
style files Zotero itself uses -- see reference_agent.py for how raw
\\bibitem text is turned into the structured dict this module consumes.

Scope is deliberately bibliography-entries-only: in-text \\cite{refN}
markers are untouched (see citation_generator.py) and \\bibitem keys are
never renumbered or reordered here -- .sort() is intentionally never
called (verified: citeproc-py's CitationStylesBibliography.bibliography()
renders self.items in registration order when sort() is skipped), so a
document's existing \\cite{ref3} always keeps resolving to the same entry
regardless of which style is applied.
"""

import html as _html
import logging
import re

logger = logging.getLogger(__name__)

# Curated subset of the ~10,844 styles citeproc-py-styles bundles -- these
# are the ones surfaced in the editor's style picker. `slug` is passed
# straight to citeproc_styles.get_style_filepath(); each has been verified
# to resolve in this environment (see the exploration that grounded this
# module: MISS on plain "vancouver"/"national-library-of-medicine" slugs,
# so intentionally omitted in favor of the styles confirmed present).
CURATED_STYLES = [
    {"id": "ieee", "label": "IEEE", "slug": "ieee"},
    {"id": "apa", "label": "APA 7th Edition", "slug": "apa"},
    {"id": "nature", "label": "Nature", "slug": "nature"},
    {"id": "acm", "label": "ACM", "slug": "association-for-computing-machinery"},
    {"id": "mla", "label": "MLA", "slug": "modern-language-association"},
    {"id": "chicago-author-date", "label": "Chicago (Author-Date)", "slug": "chicago-author-date"},
    {"id": "springer-basic-author-date", "label": "Springer (Author-Date)", "slug": "springer-basic-author-date"},
    {"id": "springer-vancouver", "label": "Springer (Vancouver/Numeric)", "slug": "springer-vancouver"},
    {"id": "iop-numeric", "label": "IOP (Numeric)", "slug": "institute-of-physics-numeric"},
    {"id": "elsevier-harvard", "label": "Elsevier (Harvard)", "slug": "elsevier-harvard"},
    {"id": "acs", "label": "American Chemical Society", "slug": "american-chemical-society"},
    {"id": "ama", "label": "American Medical Association", "slug": "american-medical-association"},
]
_SLUG_BY_ID = {s["id"]: s["slug"] for s in CURATED_STYLES}

# A hand-rolled \bibliographystyle{...}/\documentclass hint -> curated
# style id map, used to auto-select a sensible default for custom
# templates that don't otherwise declare a citation style anywhere the UI
# can read. Falls back to IEEE (numeric) when nothing matches, since this
# app's templates skew heavily engineering/CS per the built-in template set.
BIBSTYLE_HINTS = {
    "ieeetran": "ieee", "ieee": "ieee", "unsrt": "ieee", "plain": "ieee",
    "apalike": "apa", "apacite": "apa",
    "acm": "acm", "acmart": "acm",
    "naturemag": "nature",
    "achemso": "acs",
    "vancouver": "springer-vancouver",
    "spbasic": "springer-basic-author-date",
    "spphys": "springer-vancouver",
    "unsrtnat": "iop-numeric",
}


def list_citation_styles():
    return [{"id": s["id"], "label": s["label"]} for s in CURATED_STYLES]


def detect_default_style(template_source: str) -> str:
    """Best-effort default style id for a custom template, sniffed from a
    \\bibliographystyle{...} declaration. Falls back to IEEE."""
    if template_source:
        m = re.search(r'\\bibliographystyle\{([^}]+)\}', template_source)
        if m:
            hint = m.group(1).strip().lower()
            if hint in BIBSTYLE_HINTS:
                return BIBSTYLE_HINTS[hint]
    return "ieee"


_ESCAPE_MAP = {
    '&': '\\&', '%': '\\%', '#': '\\#', '_': '\\_',
    '{': '\\{', '}': '\\}', '~': '\\textasciitilde{}',
    '^': '\\textasciicircum{}', '\\': '\\textbackslash{}',
}


def _escape_latex_text(text: str) -> str:
    return re.sub(r'[&%#_{}~^\\]', lambda m: _ESCAPE_MAP[m.group(0)], text)


# citeproc-py's html formatter (see citeproc/formatter/html.py) only ever
# emits these five well-formed, non-overlapping-attribute tags, always
# properly nested/closed -- a simple linear scan (no general HTML parser)
# is sufficient and keeps this dependency-free.
_TAG_RE = re.compile(r'<(/?)(i|b|u|sup|sub|span)(?:\s[^>]*)?>')
_TAG_TO_LATEX_CMD = {'i': 'textit', 'b': 'textbf', 'u': 'underline',
                      'sup': 'textsuperscript', 'sub': 'textsubscript',
                      'span': 'textsc'}

# Numeric CSL styles (IEEE: "[1]J. Smith...", Nature/Vancouver: "1.Smith,
# J...") render the citation-number label as literal leading content of
# the bibliography entry itself, since CSL assumes it owns the numbering.
# Our \bibitem environment already supplies that number automatically in
# the compiled PDF, so a literal leading number here would double up --
# strip it once. Safe unconditionally: real bibliography text (author
# names, titles) never legitimately starts with a bare digit run
# immediately followed by "." or "]" -- that shape only ever comes from
# CSL's own citation-number widget.
_LEADING_CITE_NUMBER_RE = re.compile(r'^(?:\[\d+\]|\(\d+\)|\d+\.)\s*')


def _html_citation_to_latex(fragment: str) -> str:
    """Convert one citeproc-py HTML-formatted bibliography entry into
    LaTeX: unescape the HTML entities citeproc's formatter introduced,
    convert its five style tags to LaTeX commands, and LaTeX-escape the
    plain-text runs in between (never the inserted commands themselves)."""
    text = _html.unescape(fragment)
    out = []
    open_stack = []
    pos = 0
    for m in _TAG_RE.finditer(text):
        out.append(_escape_latex_text(text[pos:m.start()]))
        closing = m.group(1) == '/'
        cmd = _TAG_TO_LATEX_CMD[m.group(2)]
        if not closing:
            out.append(f'\\{cmd}{{')
            open_stack.append(cmd)
        elif open_stack:
            out.append('}')
            open_stack.pop()
        pos = m.end()
    out.append(_escape_latex_text(text[pos:]))
    out.extend('}' * len(open_stack))  # defensive: citeproc output is always well-formed, but never emit unbalanced LaTeX
    return ''.join(out)


def format_references_as_bibitems(structured_refs: list[dict], style_id: str) -> dict[str, str]:
    """structured_refs: CSL-JSON-shaped dicts, each with a unique 'id'
    (the \\bibitem key, e.g. 'ref3'). Returns {id: formatted_latex_text},
    one entry per input id that citeproc could render -- callers should
    fall back to the original raw text for any id missing from the
    result (malformed/empty item, or any citeproc error, which is
    caught and logged here rather than raising and losing every entry
    for one bad reference).
    """
    if not structured_refs:
        return {}

    from citeproc import CitationStylesStyle, CitationStylesBibliography, Citation, CitationItem
    from citeproc.source.json import CiteProcJSON
    from citeproc import formatter
    from citeproc_styles import get_style_filepath

    slug = _SLUG_BY_ID.get(style_id, _SLUG_BY_ID["ieee"])

    try:
        style_path = get_style_filepath(slug)
        style = CitationStylesStyle(style_path, validate=False)
    except Exception:
        logger.warning("CSL style '%s' failed to load; leaving references unformatted", style_id, exc_info=True)
        return {}

    try:
        source = CiteProcJSON(structured_refs)
        bib = CitationStylesBibliography(style, source, formatter.html)
        registered_ids = []
        for ref in structured_refs:
            ref_id = str(ref["id"])
            bib.register(Citation([CitationItem(ref_id)]))
            registered_ids.append(ref_id)
        # Deliberately no bib.sort() -- see module docstring.
        rendered = bib.bibliography()
    except Exception:
        logger.warning("citeproc-py failed to render bibliography for style '%s'", style_id, exc_info=True)
        return {}

    result = {}
    for ref_id, entry in zip(registered_ids, rendered):
        try:
            latex_text = _html_citation_to_latex(str(entry))
            result[ref_id] = _LEADING_CITE_NUMBER_RE.sub('', latex_text).strip()
        except Exception:
            logger.warning("Failed converting rendered entry for '%s' to LaTeX", ref_id, exc_info=True)
    return result
