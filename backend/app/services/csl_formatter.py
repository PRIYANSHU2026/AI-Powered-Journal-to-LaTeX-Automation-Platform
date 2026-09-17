"""CSL (Citation Style Language) bibliography formatting via citeproc-py.

Formats already-extracted, per-reference structured data (title/authors/
year/journal/DOI) into a properly styled bibliography entry for a chosen
journal citation style (IEEE, APA, Nature, ...), using the same open CSL
style files Zotero itself uses -- see reference_agent.py for how raw
\\bibitem text is turned into the structured dict this module consumes.

Two entry points, deliberately kept separate:

- format_references_as_bibitems() / reformat_bibitems_with_style() (in
  reference_agent.py): bibliography-entries-only, RESTYLES an already-
  generated document in place. .sort() is intentionally never called here
  (verified: citeproc-py's CitationStylesBibliography.bibliography()
  renders self.items in registration order when sort() is skipped), so a
  document's existing \\cite{ref3} always keeps resolving to the same
  entry regardless of which style is applied -- safe because this path
  never touches in-text markers either.
- format_references_full() / render_intext_citation(): used at INITIAL
  generation (see reference_agent.build_reference_context), where there
  is no existing document to keep stable yet. This DOES sort (a real
  reorder for author-date styles like APA; a confirmed no-op for styles
  with no <bibliography><sort>, like IEEE) and also renders in-text
  citation clusters, not just bibliography entries -- see
  citation_generator.format_intext_citations for why numeric-style
  documents still use \\cite{refN} while non-numeric ones substitute
  citeproc's own rendered text directly.
"""

import html as _html
import logging
import re
from dataclasses import dataclass, field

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


def _load_style(style_id: str):
    """Load the CitationStylesStyle for a curated style id, or None if it
    can't be loaded (unknown id, or a corrupt/missing bundled style file)
    -- callers treat None as "leave references unformatted", the existing
    fail-open contract for every citeproc-backed function in this module.
    """
    from citeproc import CitationStylesStyle
    from citeproc_styles import get_style_filepath

    slug = _SLUG_BY_ID.get(style_id, _SLUG_BY_ID["ieee"])
    try:
        style_path = get_style_filepath(slug)
        return CitationStylesStyle(style_path, validate=False)
    except Exception:
        logger.warning("CSL style '%s' failed to load; leaving references unformatted", style_id, exc_info=True)
        return None


def _style_is_numeric(style) -> bool:
    """True if the CSL style's own <info><category citation-format="..."/>
    declares it numeric (bracketed in-text numbers, e.g. IEEE's "[1]") --
    the only category (of "numeric"/"author-date"/"author") whose in-text
    form already matches what this codebase's plain, no-natbib/biblatex
    \\bibitem produces natively. Citeproc-py doesn't parse/expose this
    itself (verified: no "citation-format" handling anywhere in the
    installed package) -- read it directly from the style's own XML via
    citeproc-py's own public xpath_search helper.
    """
    categories = style.root.xpath_search("cs:info/cs:category[@citation-format]")
    return bool(categories) and categories[0].get("citation-format") == "numeric"


def is_numeric_style(style_id: str) -> bool:
    """Standalone version of _style_is_numeric for callers that only have
    a style_id, not an already-loaded style object. Fails open to True
    (today's numeric \\cite{refN}/\\bibitem behavior, unchanged) if the
    style can't be loaded at all.
    """
    style = _load_style(style_id)
    return True if style is None else _style_is_numeric(style)


@dataclass
class StyledReferences:
    """Result of format_references_full: one reference list, formatted
    and ordered for one specific style. `order` and `bibliography` are
    always the same length and in the same (post-sort) sequence; `_bib`
    is the live citeproc bibliography, kept only so
    render_intext_citation can render in-text citation clusters against
    these SAME registered items -- never use it for anything else.
    """
    order: list[str]              # ref ids, in the style's own printed order
    bibliography: dict[str, str]  # ref_id -> rendered LaTeX bibliography entry text
    is_numeric: bool
    _bib: object = field(repr=False)


def format_references_full(structured_refs: list[dict], style_id: str) -> "StyledReferences | None":
    """Like format_references_as_bibitems, but for INITIAL generation
    (see the module docstring for why this is a separate entry point):
    sorts entries into the style's own bibliography order via bib.sort()
    -- confirmed a no-op for styles with no <bibliography><sort> (e.g.
    IEEE) and a real reorder for ones that have it (e.g. APA: author ->
    date -> title) -- and keeps the live CitationStylesBibliography
    around so render_intext_citation can render in-text citation
    clusters against the same registered items afterward.

    Returns None (logged) on any citeproc failure, empty input, or a
    citeproc run that renders zero usable entries -- matching this
    module's existing fail-open contract. Callers must fall back to
    plain/unstyled text, never raise.
    """
    if not structured_refs:
        return None

    from citeproc import CitationStylesBibliography, Citation, CitationItem
    from citeproc.source.json import CiteProcJSON
    from citeproc import formatter

    style = _load_style(style_id)
    if style is None:
        return None

    try:
        source = CiteProcJSON(structured_refs)
        bib = CitationStylesBibliography(style, source, formatter.html)
        for ref in structured_refs:
            bib.register(Citation([CitationItem(str(ref["id"]))]))
        bib.sort()
        order = list(bib.keys)
        rendered = bib.bibliography()
    except Exception:
        logger.warning("citeproc-py failed to render bibliography for style '%s'", style_id, exc_info=True)
        return None

    bibliography = {}
    for ref_id, entry in zip(order, rendered):
        try:
            latex_text = _html_citation_to_latex(str(entry))
            bibliography[ref_id] = _LEADING_CITE_NUMBER_RE.sub('', latex_text).strip()
        except Exception:
            logger.warning("Failed converting rendered entry for '%s' to LaTeX", ref_id, exc_info=True)

    if not bibliography:
        return None

    return StyledReferences(order=order, bibliography=bibliography, is_numeric=_style_is_numeric(style), _bib=bib)


def _unresolved_intext_item(item) -> str:
    # Defensive only: render_intext_citation is always called with ref
    # ids drawn from a StyledReferences that already successfully
    # registered them, so citeproc should never actually report one as
    # unresolved here. If it somehow does, fail visibly in the output
    # rather than silently -- a stray "?refN?" in a compiled PDF is a
    # much easier bug to spot and report than citation text that's
    # simply missing or subtly wrong.
    logger.warning("citeproc citation item '%s' could not be resolved while rendering an in-text citation", item.key)
    return f"?{item.key}?"


def render_intext_citation(styled: StyledReferences, ref_ids: list[str]) -> str:
    """Render one in-text citation cluster (e.g. "[3]" for IEEE, or
    "(Smith, 2020)" for APA) for the given ref ids, in the style
    `styled` was built for.

    MUST be called in the same order citations actually appear in the
    document body: citeproc-py accumulates ibid/subsequent-citation
    state across sequential .cite() calls on the same bibliography
    object, so calling out of document order produces wrong ibid text
    for styles that use it (not a crash -- just wrong-looking output).
    """
    from citeproc import Citation, CitationItem

    citation = Citation([CitationItem(rid) for rid in ref_ids])
    styled._bib.register(citation)
    rendered = styled._bib.cite(citation, _unresolved_intext_item)
    return _html_citation_to_latex(str(rendered))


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

    from citeproc import CitationStylesBibliography, Citation, CitationItem
    from citeproc.source.json import CiteProcJSON
    from citeproc import formatter

    style = _load_style(style_id)
    if style is None:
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
