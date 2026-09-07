"""Reference Agent — Converts raw bibliography text into LaTeX \\bibitem entries."""

import asyncio
import logging
import re

from app.services import csl_formatter
from app.services import crossref_lookup

logger = logging.getLogger(__name__)

# Very common structured signals in extracted reference text: a quoted
# title (IEEE/ACM-style) and an author list in either "Initials Lastname"
# (IEEE) or "Lastname, Initials" (APA) order. Deliberately conservative --
# see extract_structured_reference below for why a low-confidence guess is
# worse than no guess here (the raw \bibitem text is always a safe
# fallback, so a missed structuring opportunity costs nothing).
_TITLE_QUOTE_RE = re.compile(r'[\u201c"]([^\u201d"]{8,300})[\u201d"]')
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


def _parse_authors(segment: str) -> list:
    ieee_matches = _IEEE_AUTHOR_RE.findall(segment)
    apa_matches = _APA_AUTHOR_RE.findall(segment)
    if ieee_matches and len(ieee_matches) >= len(apa_matches):
        return [{"family": last, "given": initials.strip()} for initials, last in ieee_matches]
    if apa_matches:
        return [{"family": last, "given": initials.strip()} for last, initials in apa_matches]
    return []


def extract_structured_reference(raw_text: str, ref_id: str) -> dict | None:
    """Regex-heuristic raw bibliography text -> CSL-JSON dict, or None if
    not confident enough (no quoted title, or no parseable author list)
    to attempt structured formatting for this entry at all."""
    text = raw_text.strip()
    if not text:
        return None

    title_match = _TITLE_QUOTE_RE.search(text)
    if not title_match:
        return None
    # Strip a trailing comma too, not just a period -- IEEE-style sources
    # often place the comma introducing the venue INSIDE the closing
    # quote (..."Title," Venue...); leaving it in the captured title
    # would double up once the CSL macro adds its own separator comma.
    title = title_match.group(1).strip().rstrip('.,')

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
        matches = list(_BIBITEM_RE.finditer(bibitems_block))
        if not matches:
            return bibitems_block

        entries = []
        for i, m in enumerate(matches):
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(bibitems_block)
            entries.append((m.group(1), bibitems_block[start:end].strip()))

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

        to_format = [item for _, _, item in structured if item]
        formatted_map = csl_formatter.format_references_as_bibitems(to_format, style_id) if to_format else {}

        return "\n".join(
            f"\\bibitem{{{key}}} {formatted_map.get(key, raw_text)}"
            for key, raw_text, _ in structured
        )
    except Exception:
        logger.warning("reformat_bibitems_with_style failed for style '%s'; returning original block", style_id, exc_info=True)
        return bibitems_block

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
                    items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")
                    current_ref = []
                continue

            # Check if this line starts a new reference entry
            # Matches: "[1]", "[1] ", "1. " (must have space to avoid DOI false positives)
            if re.match(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s+", stripped):
                # Save the previous reference if we have one
                if current_ref:
                    ref_count += 1
                    ref_text = " ".join(current_ref)
                    items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")
                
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
            items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")

        # If we failed to find any numbered items but there's text,
        # just wrap the whole thing in one bibitem so it doesn't break LaTeX.
        if not items and references_text.strip():
            items.append(f"\\bibitem{{ref1}} {references_text.strip()}")

        return "\n".join(items)

reference_agent = ReferenceAgent()
