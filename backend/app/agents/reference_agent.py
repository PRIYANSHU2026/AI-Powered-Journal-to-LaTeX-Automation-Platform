"""Reference Agent — Converts raw bibliography text into LaTeX \\bibitem entries."""

import asyncio
import logging
import re
from dataclasses import dataclass

from app.services import csl_formatter
from app.services import crossref_lookup
from app.latex.citation_generator import citation_generator

logger = logging.getLogger(__name__)

# Very common structured signals in extracted reference text: a quoted
# title (IEEE/ACM-style) and an author list in either "Initials Lastname"
# (IEEE) or "Lastname, Initials" (APA) order. Deliberately conservative --
# see extract_structured_reference below for why a low-confidence guess is
# worse than no guess here (the raw \bibitem text is always a safe
# fallback, so a missed structuring opportunity costs nothing).
#
# Three quote families, {1,2} on both sides of each: real OCR/copy-paste
# text routinely produces MISMATCHED smart quotes (both sides rendering as
# the same "closing" character, e.g. an opening U+201C lost in extraction
# and both ends showing U+201D -- directly observed: ""Title"" using only
# U+201D twice) and DOUBLED single quotes used in place of double quotes
# entirely (''Title'' -- also directly observed, two U+2018/U+2019 in a
# row). A strict open/close pairing would miss both of these common,
# genuinely-unambiguous cases -- there is exactly one quoted span either
# way, so accepting 1-or-2 of either character on each side costs no
# precision (still requires the SAME quote family on both ends, so
# ordinary prose apostrophes -- one character, not a matching pair 8+
# chars apart -- don't spuriously qualify).
_TITLE_QUOTE_RE = re.compile(
    r'[\u201c\u201d]{1,2}(?P<dq>[^\u201c\u201d]{8,300})[\u201c\u201d]{1,2}'
    r'|[\u2018\u2019]{1,2}(?P<sq>[^\u2018\u2019]{8,300})[\u2018\u2019]{1,2}'
    r'|"(?P<straight>[^"]{8,300})"'
)
_YEAR_RE = re.compile(r'\b(?:19|20)\d{2}\b')
# [^\W\d_] matches a single Unicode "letter" (re's \w is Unicode-aware by
# default in Python 3, so subtracting digits/underscore leaves only
# letters, ASCII or not). Plain [A-Za-z] here previously truncated any
# accented surname mid-string (e.g. "Garc\u00eda" -> "Garc", and "M\u00fcller"
# dropped from the match entirely) since it simply stopped matching at
# the first non-ASCII letter -- a confidently-WRONG result, not a safe
# fallback, so this needed a real fix rather than just falling back.
_NAME_CHARS = r"(?:[^\W\d_]|['\-])"
_IEEE_AUTHOR_RE = re.compile(r"([A-Z]\.(?:\s?[A-Z]\.)*)\s+([A-Z]" + _NAME_CHARS + r"+)")
_APA_AUTHOR_RE = re.compile(r"([A-Z]" + _NAME_CHARS + r"+),\s*((?:[A-Z]\.\s*)+)")
_VENUE_RE = re.compile(r'[,\s]*([A-Z][A-Za-z0-9 .&\-]{4,80}?)(?=,?\s*(?:vol\.|no\.|pp\.|\d{4}|$))')
_BIBITEM_RE = re.compile(r'\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}')


_FULLNAME_WORD_RE = re.compile(r"^[^\W\d_]" + _NAME_CHARS + r"*$")


def _parse_fullname_authors(segment: str) -> list:
    """Fallback for citations that list authors as full names with no
    initials at all -- "Tianrui Zhang, Jianan Xu, ..." or
    "Zuping Cao; Lili Lu; ..." -- common enough in real reference lists
    (directly observed) that neither _IEEE_AUTHOR_RE nor _APA_AUTHOR_RE,
    which both require a period-separated initial, can match at all.

    Deliberately requires EVERY comma/semicolon/"and"-separated chunk in
    the segment to look like a plausible name (2-4 capitalized,
    letter-only-ish words) -- a single such match is too easy to confuse
    with an incidental capitalized-word-pair elsewhere (a venue name, a
    title fragment), but demanding the WHOLE list be clean is a much
    stronger signal this genuinely is an author list. Bails (returns [])
    on the first chunk that doesn't fit -- e.g. one with a middle initial
    ("Jacob P. Cherian") or a single mononym ("Selpi") -- rather than
    silently dropping just that one author, which would misrepresent the
    author list the same way an unhandled "et al." would.
    """
    chunks = [c.strip() for c in re.split(r'\s*[,;]\s*|\s+and\s+', segment.strip()) if c.strip()]
    if len(chunks) < 2:
        return []
    authors = []
    for chunk in chunks:
        # In "A Author, B Writer, and C Scholar" the comma alternative above
        # wins at ", and " (leftmost match), so the final chunk keeps its
        # leading "and" -- and "and" is lowercase, so the all-chunks-look-like
        # -names test below rejected the ENTIRE list over that one word. The
        # Oxford comma is the norm in real bibliographies, so this silently
        # cost the majority of full-name citations: 0 of 19 references in one
        # real project structured, which made every citation style degrade to
        # plain numeric.
        chunk = re.sub(r'^(?:and|&)\s+', '', chunk, flags=re.IGNORECASE).strip()
        words = chunk.split()
        if not (2 <= len(words) <= 4) or not all(
            w[0].isupper() and _FULLNAME_WORD_RE.match(w) for w in words
        ):
            return []
        authors.append({"family": words[-1], "given": " ".join(words[:-1])})
    return authors


def _parse_authors(segment: str) -> list:
    ieee_matches = _IEEE_AUTHOR_RE.findall(segment)
    apa_matches = _APA_AUTHOR_RE.findall(segment)
    if ieee_matches and len(ieee_matches) >= len(apa_matches):
        return [{"family": last, "given": initials.strip()} for initials, last in ieee_matches]
    if apa_matches:
        return [{"family": last, "given": initials.strip()} for last, initials in apa_matches]
    return _parse_fullname_authors(segment)



# Tokens that end in a period WITHOUT ending a sentence, so the period after
# them never marks the author/title boundary in the period-separated format.
_NON_TERMINAL_ABBREV = frozenset({
    "vol", "no", "nos", "pp", "p", "ed", "eds", "al", "jr", "sr", "fig", "figs",
    "ch", "chap", "sec", "tech", "rep", "univ", "inst", "dept", "proc", "conf",
    "trans", "j", "int", "natl", "rev", "approx", "est", "etc", "vs",
})
# "X", "G.-Q", "K.-D" -- an initials cluster, not a surname ending a clause.
_INITIALS_RE = re.compile(r"[A-Z](?:\.?-?[A-Z])*\.?$")


def _sentence_period_positions(text: str) -> list:
    """Offsets of each '. ' that plausibly ends a clause rather than an
    initial ("X. Luo", "G.-Q. Zeng") or an abbreviation ("vol.", "pp.")."""
    out = []
    for m in re.finditer(r"\.\s+", text):
        word = re.search(r"([^\s,;]+)$", text[:m.start()])
        w = word.group(1) if word else ""
        if not w or _INITIALS_RE.fullmatch(w) or w.lower().strip(".") in _NON_TERMINAL_ABBREV:
            continue
        out.append(m)
    return out


def _structure_period_separated(text: str, ref_id: str) -> dict | None:
    """Parse the unquoted, period-separated reference format:

        Tianrui Zhang, Jianan Xu, and Weibo Zhao. A hybrid method of traffic
        congestion prediction and control. vol. 2023, pages 36471--36491, 2023.

    _TITLE_QUOTE_RE cannot see a title here because there are no quotes at
    all, so every entry in a bibliography written this way was rejected --
    and with nothing structured, citeproc has nothing to render and the
    requested style silently degrades to plain numeric output. Confirmed on
    a real project: 0 of 19 references structured, so selecting APA changed
    nothing about the generated document.

    Confidence comes from the same gate the quoted path uses: the author
    segment must parse as a real author list. If it doesn't, this returns
    None and the entry keeps its raw text, exactly as before.
    """
    bounds = _sentence_period_positions(text)
    if not bounds:
        return None

    author_segment = text[:bounds[0].start()]
    if re.search(r"\bet\s*\.?\s*al\b", author_segment, re.IGNORECASE):
        return None
    authors = _parse_authors(author_segment)
    if not authors:
        return None

    rest_start = bounds[0].end()
    title_end = bounds[1].start() if len(bounds) > 1 else len(text)
    title = text[rest_start:title_end].strip().rstrip(".,")
    if len(title) < 8 or " " not in title:
        return None

    result = {"id": ref_id, "type": "article-journal", "title": title, "author": authors}

    year_match = _YEAR_RE.search(text[title_end:]) or _YEAR_RE.search(text)
    if year_match:
        result["issued"] = {"date-parts": [[int(year_match.group(0))]]}

    venue_match = _VENUE_RE.match(text[title_end:])
    if venue_match:
        venue = venue_match.group(1).strip().rstrip(",").rstrip(".")
        if venue:
            result["container-title"] = venue
    return result


def extract_structured_reference(raw_text: str, ref_id: str) -> dict | None:
    """Regex-heuristic raw bibliography text -> CSL-JSON dict, or None if
    not confident enough (no quoted title, or no parseable author list)
    to attempt structured formatting for this entry at all."""
    text = raw_text.strip()
    if not text:
        return None

    title_match = _TITLE_QUOTE_RE.search(text)
    if not title_match:
        # No quoted title -- try the unquoted, period-separated form before
        # giving up. See _structure_period_separated.
        return _structure_period_separated(text, ref_id)
    # Strip a trailing comma too, not just a period -- IEEE-style sources
    # often place the comma introducing the venue INSIDE the closing
    # quote (..."Title," Venue...); leaving it in the captured title
    # would double up once the CSL macro adds its own separator comma.
    captured_title = title_match.group('dq') or title_match.group('sq') or title_match.group('straight')
    title = captured_title.strip().rstrip('.,')

    author_segment = text[:title_match.start()]
    # "et al." means the source is explicitly telling us there are MORE
    # authors it isn't naming -- rendering just the captured first author
    # as if they were the complete, sole author list would misrepresent
    # authorship rather than merely under-format it, so this bails to the
    # safe raw fallback instead of confidently emitting a wrong entry.
    if re.search(r'\bet\s*\.?\s*al\b', author_segment, re.IGNORECASE):
        return None

    authors = _parse_authors(author_segment)
    if not authors:
        return None

    result = {"id": ref_id, "type": "article-journal", "title": title, "author": authors}

    year_match = _YEAR_RE.search(text)
    if year_match:
        result["issued"] = {"date-parts": [[int(year_match.group(0))]]}

    venue_match = _VENUE_RE.match(text[title_match.end():])
    if venue_match:
        venue = venue_match.group(1).strip().rstrip(',').rstrip('.')
        if venue:
            result["container-title"] = venue

    return result


async def _lookup_or_none(doi):
    return await crossref_lookup.lookup_doi(doi) if doi else None


def _split_bibitems(bibitems_block: str) -> list[tuple[str, str]]:
    """Split an existing \\bibitem{key} raw text \\bibitem{key} raw text...
    block into [(key, raw_text), ...] pairs, in document order. Shared by
    reformat_bibitems_with_style (restyle an existing document) and
    build_reference_context (style-aware initial generation) -- both need
    the exact same split, and used to each do it independently."""
    matches = list(_BIBITEM_RE.finditer(bibitems_block))
    entries = []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(bibitems_block)
        entries.append((m.group(1), bibitems_block[start:end].strip()))
    return entries


async def _structure_bibitems(entries: list[tuple[str, str]]) -> list[tuple[str, str, dict | None]]:
    """For each (key, raw_text) pair: try to structure it into a CSL-JSON
    dict (extract_structured_reference), enriched with real CrossRef
    metadata when a DOI is present. Returns (key, raw_text, structured)
    triples in the same order, `structured` is None for any entry not
    confident enough to structure (see extract_structured_reference) --
    callers fall back to that entry's own raw_text, never drop it.
    Shared by reformat_bibitems_with_style and build_reference_context.
    """
    dois = [crossref_lookup.extract_doi(raw) for _, raw in entries]
    crossref_results = await asyncio.gather(*(_lookup_or_none(doi) for doi in dois))

    structured = []
    for (key, raw_text), crossref_data in zip(entries, crossref_results):
        base = extract_structured_reference(raw_text, key)
        if crossref_data:
            merged = dict(base or {})
            merged.update({k: v for k, v in crossref_data.items() if v})
            merged["id"] = key
            structured.append((key, raw_text, merged))
        else:
            structured.append((key, raw_text, base))
    return structured


async def reformat_bibitems_with_style(bibitems_block: str, style_id: str) -> str:
    """Re-render an existing \\bibitem{...}...\\bibitem{...} block in a
    different citation style via csl_formatter, preserving every
    \\bibitem KEY and ORDER exactly -- existing \\cite{refN} markers
    elsewhere in the document keep resolving unchanged. Any entry that
    can't be confidently structured (see extract_structured_reference)
    is left byte-for-byte as it was; any citeproc/network failure
    degrades to returning the original block untouched (never raises
    into the caller, matching this codebase's fail-open-but-log pattern
    for AI/formatting steps that must never block a save).
    """
    try:
        entries = _split_bibitems(bibitems_block)
        if not entries:
            return bibitems_block

        structured = await _structure_bibitems(entries)

        to_format = [item for _, _, item in structured if item]
        formatted_map = csl_formatter.format_references_as_bibitems(to_format, style_id) if to_format else {}

        return "\n".join(
            f"\\bibitem{{{key}}} {formatted_map.get(key, raw_text)}"
            for key, raw_text, _ in structured
        )
    except Exception:
        logger.warning("reformat_bibitems_with_style failed for style '%s'; returning original block", style_id, exc_info=True)
        return bibitems_block


# Redefines the kernel's \@biblabel (the "[N]" bracket every plain-LaTeX
# \bibitem stamps automatically, independent of what text follows it) to
# emit nothing. \@ifundefined guards against a class that doesn't define
# \@biblabel at all (silently no-ops rather than hard-erroring the whole
# compile). thebibliography is itself a TeX group, so this automatically
# reverts at \end{thebibliography} -- prefixed only for non-numeric
# styles (APA/Chicago/... print author-year, never a bracket number).
_BIBLABEL_SUPPRESSION = "\\makeatletter\\@ifundefined{@biblabel}{}{\\renewcommand{\\@biblabel}[1]{}}\\makeatother\n"


@dataclass
class ReferenceFormattingContext:
    """Everything template_filler.py needs to embed a style-aware
    bibliography and in-text citations for ONE generation. Built once by
    build_reference_context() and threaded through fill_template()."""
    bibitems_block: str                                # ready to embed between \begin{thebibliography}{N} and \end{thebibliography}
    num_references: int                                 # total reference count, for [N] marker range validation
    is_numeric: bool                                     # True: keep \cite{refN} (bracket numbers render natively). False: substitute citeproc's own rendered text.
    styled_refs: "csl_formatter.StyledReferences | None"  # needed by citation_generator.format_intext_citations when is_numeric is False
    structured_refs: list[dict]                          # CSL-JSON dicts actually used, for exporting real .bib entries (see citation_generator.structured_ref_to_bibtex) -- may be [] if nothing could be structured


def _assemble_styled_bibitems(
    structured: list[tuple[str, str, dict | None]], styled: "csl_formatter.StyledReferences"
) -> tuple[str, list[str]]:
    """Given (key, raw_text, structured_or_None) triples (see
    _structure_bibitems) and the StyledReferences citeproc rendered from
    the structured subset of them, build the final \\bibitem block text in
    the STYLE's OWN order (styled.order), not extraction order -- with
    \\@biblabel suppressed for a non-numeric style. Entries citeproc
    couldn't structure/render fall back to their own raw text, appended
    after the styled ones in their original relative order -- a
    partially-structured reference list falling back for a few entries is
    still far better than discarding the whole styled result for all of
    them. Returns (bibitems_block, ordered_keys) -- callers need
    ordered_keys' length for num_references. Shared by
    build_reference_context (fresh generation) and
    restyle_document_citations (restyling an existing document).
    """
    raw_by_key = {key: raw_text for key, raw_text, _ in structured}
    ordered_keys = list(styled.order) + [k for k in raw_by_key if k not in styled.order]
    bibitems_block = "\n".join(
        f"\\bibitem{{{key}}} {styled.bibliography.get(key, raw_by_key[key])}"
        for key in ordered_keys
    )
    if not styled.is_numeric:
        bibitems_block = _BIBLABEL_SUPPRESSION + bibitems_block
    return bibitems_block, ordered_keys


async def build_reference_context(references_text: str, style_id: str) -> ReferenceFormattingContext:
    """Style-aware counterpart to ReferenceAgent.process_references(),
    used at INITIAL generation, where the raw references TEXT (not yet
    split into \\bibitem{} form) is all there is. See
    restyle_document_citations for the equivalent used on an ALREADY-
    generated document, which starts from an existing \\bibitem block
    plus body text instead.

    Never raises: any citeproc/network/parsing failure, or a reference
    list citeproc can't usefully structure at all, degrades to today's
    plain process_references() output with is_numeric=True (so no
    \\@biblabel suppression gets applied to bracket-numbered text that
    still needs its bracket numbers) -- i.e. exactly today's behavior,
    unchanged.
    """
    plain_block = ReferenceAgent.process_references(references_text)
    fallback = ReferenceFormattingContext(
        bibitems_block=plain_block,
        num_references=plain_block.count("\\bibitem"),
        is_numeric=True,
        styled_refs=None,
        structured_refs=[],
    )
    if not plain_block.strip():
        return fallback

    try:
        entries = _split_bibitems(plain_block)
        if not entries:
            return fallback

        structured = await _structure_bibitems(entries)
        to_format = [item for _, _, item in structured if item]
        styled = csl_formatter.format_references_full(to_format, style_id) if to_format else None
        if styled is None:
            return fallback

        bibitems_block, ordered_keys = _assemble_styled_bibitems(structured, styled)

        return ReferenceFormattingContext(
            bibitems_block=bibitems_block,
            num_references=len(ordered_keys),
            is_numeric=styled.is_numeric,
            styled_refs=styled,
            structured_refs=[item for _, _, item in structured if item],
        )
    except Exception:
        logger.warning("build_reference_context failed for style '%s'; falling back to plain references", style_id, exc_info=True)
        return fallback


# Matches the SAME span the frontend's findBibliographyBlock (LatexEditorPage.jsx)
# looks for -- the inner content between \begin{thebibliography}{...} and
# \end{thebibliography}, group(1).
_THEBIBLIOGRAPHY_RE = re.compile(
    r'\\begin\{thebibliography\}(?:\{[^}]*\})?([\s\S]*?)\\end\{thebibliography\}'
)


async def restyle_document_citations(latex_content: str, style_id: str) -> str:
    """Full restyle of an ALREADY-GENERATED document: unlike
    reformat_bibitems_with_style (bibliography TEXT only, keys/order
    always preserved -- kept as-is for callers that still want that
    narrower, more conservative behavior), this ALSO reorders the
    bibliography into the style's own order and converts every in-text
    citation marker in the body to match, exactly like a fresh
    style-aware generation would (see build_reference_context). Handles
    a body in EITHER state: already-existing \\cite{...} commands (a
    document previously generated by this pipeline) or raw [N]/[N,M]
    bracket markers that were never converted at all (a document from
    before this feature existed, or whose body was saved before its
    citations were processed) -- see
    citation_generator.restyle_body_for_style.

    Reordering the bibliography is safe here even though this is an
    EXISTING document: \\cite{ref3} resolves by KEY, not by \\bibitem's
    physical position in the list, so LaTeX prints the correct (new)
    number automatically regardless of where ref3 ends up. Converting
    \\cite{} to rendered author-date text is likewise safe, since the key
    inside \\cite{...} is exactly what tells citation_generator.
    restyle_existing_citations which reference it is.

    Never raises: any failure, or a reference list citeproc can't
    usefully structure at all, falls back to reformat_bibitems_with_style's
    narrower (but still always-safe) behavior -- the body's \\cite{}
    markers are left completely untouched in that case, matching
    reformat_bibitems_with_style's own existing contract.
    """
    match = _THEBIBLIOGRAPHY_RE.search(latex_content)
    if not match:
        return latex_content

    span_start = match.start()
    span_end = match.end()
    bibliography_block = match.group(1)
    body_before = latex_content[:span_start]
    body_after = latex_content[span_end:]

    try:
        entries = _split_bibitems(bibliography_block)
        if not entries:
            return latex_content

        structured = await _structure_bibitems(entries)
        to_format = [item for _, _, item in structured if item]
        styled = csl_formatter.format_references_full(to_format, style_id) if to_format else None

        if styled is None:
            # citeproc couldn't structure anything usable -- fall back to
            # the narrower, always-safe restyle (bibliography text only,
            # order/keys untouched) rather than leaving the document
            # completely unchanged.
            new_block = await reformat_bibitems_with_style(bibliography_block, style_id)
            return latex_content[:span_start] + f"\\begin{{thebibliography}}{{10}}\n{new_block}\n\\end{{thebibliography}}" + latex_content[span_end:]

        bibitems_block, ordered_keys = _assemble_styled_bibitems(structured, styled)
        num_references = len(ordered_keys)

        # Convert citations in the body -- BEFORE and AFTER the
        # bibliography span, kept separate so replacing them (which
        # changes text length) never has to re-locate the bibliography
        # span afterward. Both calls share the same `styled` object, so
        # citeproc's ibid/subsequent-citation state still accumulates in
        # correct document reading order across the two calls.
        # restyle_body_for_style handles EITHER marker shape the body
        # might currently have -- existing \cite{...} commands, or raw
        # [N] brackets never converted at all (see its own docstring).
        new_body_before = citation_generator.restyle_body_for_style(body_before, num_references, styled)
        new_body_after = citation_generator.restyle_body_for_style(body_after, num_references, styled)

        return (
            new_body_before
            + f"\\begin{{thebibliography}}{{10}}\n{bibitems_block}\n\\end{{thebibliography}}"
            + new_body_after
        )
    except Exception:
        logger.warning("restyle_document_citations failed for style '%s'; leaving document unchanged", style_id, exc_info=True)
        return latex_content


# TeX specials that appear routinely in bibliography text extracted from a
# PDF and are ACTIVE characters if passed through unescaped. '&' is the one
# that actually breaks documents: a conference name like "Electrical,
# Electronics & Digital Healthcare Technologies" put a bare '&' inside a
# \bibitem, which TeX reads as an alignment tab -- "Misplaced alignment tab
# character &" (confirmed directly: 3 of one paper's 22 references).
# Backslashes and braces are deliberately NOT escaped, so any real LaTeX a
# caller already put in a reference (\textit{...}, an accent macro) keeps
# working; the negative lookbehind stops an already-escaped "\%" from
# becoming "\\%".
_BIBITEM_SPECIALS_RE = re.compile(r'(?<!\\)([&%#_$])')


def _escape_bibitem_text(text: str) -> str:
    """Escape the TeX specials that make a plain-text reference fail to compile."""
    return _BIBITEM_SPECIALS_RE.sub(r'\\\1', text)


class ReferenceAgent:
    @staticmethod
    def process_references(references_text: str) -> str:
        """Process a raw bibliography string into LaTeX \\bibitem entries."""
        if not references_text.strip():
            return ""

        # Pre-process: sometimes OCR squashes everything into one line.
        # To avoid splitting on DOIs (10.1109) or decimals (1.5), we require a space.
        # We only match [1] or 1. (followed by space).
        text = re.sub(
            r'(?<!^)(?<!\n)\s*(\[\d{1,3}\]|\b\d{1,3}\.\s+(?=[A-Z]))', 
            r'\n\1', 
            references_text.strip()
        )
        
        lines = text.split("\n")
        items = []
        current_ref = []
        ref_count = 0

        for line in lines:
            stripped = line.strip()
            if not stripped:
                # If we hit an empty line and have a current reference, save it
                if current_ref:
                    ref_count += 1
                    ref_text = " ".join(current_ref)
                    items.append(f"\\bibitem{{ref{ref_count}}} {_escape_bibitem_text(ref_text)}")
                    current_ref = []
                continue

            # Check if this line starts a new reference entry
            # Matches: "[1]", "[1] ", "1. " (must have space to avoid DOI false positives)
            if re.match(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s+", stripped):
                # Save the previous reference if we have one
                if current_ref:
                    ref_count += 1
                    ref_text = " ".join(current_ref)
                    items.append(f"\\bibitem{{ref{ref_count}}} {_escape_bibitem_text(ref_text)}")
                
                # Strip the numbering marker from the beginning
                cleaned = re.sub(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s+", "", stripped)
                current_ref = [cleaned]
            else:
                # Continuation of the current reference
                current_ref.append(stripped)

        # Catch the last reference
        if current_ref:
            ref_count += 1
            ref_text = " ".join(current_ref)
            items.append(f"\\bibitem{{ref{ref_count}}} {_escape_bibitem_text(ref_text)}")

        # If we failed to find any numbered items but there's text,
        # just wrap the whole thing in one bibitem so it doesn't break LaTeX.
        if not items and references_text.strip():
            items.append(f"\\bibitem{{ref1}} {_escape_bibitem_text(references_text.strip())}")

        return "\n".join(items)

reference_agent = ReferenceAgent()
