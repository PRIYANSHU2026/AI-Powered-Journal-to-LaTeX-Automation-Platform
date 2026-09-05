"""Section classifier — builds structured document representation from spatially-sorted elements.

Accepts the new element list from DocumentParser and produces a classified dict
compatible with template_filler.py.
"""

import re
import logging

logger = logging.getLogger(__name__)

# Element type constants (must match document_parser.py)
TITLE = "TITLE"
AUTHOR = "AUTHOR"
AFFILIATION = "AFFILIATION"
EMAIL = "EMAIL"
ORCID = "ORCID"
ABSTRACT = "ABSTRACT"
KEYWORDS = "KEYWORDS"
SECTION = "SECTION"
SUBSECTION = "SUBSECTION"
PARAGRAPH = "PARAGRAPH"
FIGURE = "FIGURE"
FIGURE_CAPTION = "FIGURE_CAPTION"
TABLE = "TABLE"
TABLE_CAPTION = "TABLE_CAPTION"
EQUATION = "EQUATION"
REFERENCE = "REFERENCE"


# ─── Heading patterns for fallback (text-only classification) ───
_PREFIX = r"(?:(?:[IVXivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?\s*"

SECTION_PATTERNS = [
    ("abstract", [r"(?i)^\s*abstract\s*$", r"(?i)^\s*abstract\s*[:\-—]"]),
    ("keywords", [r"(?i)^\s*keywords?\s*[:\-—]", r"(?i)^\s*index\s+terms?\s*[:\-—]", r"(?i)^\s*key\s*words?\s*$"]),
    ("introduction", [rf"(?i)^\s*{_PREFIX}(?:introduction)\s*$"]),
    ("literature_review", [rf"(?i)^\s*{_PREFIX}(?:literature\s+review|related\s+work|previous\s+work|background|prior\s+work)\s*$"]),
    ("methodology", [rf"(?i)^\s*{_PREFIX}(?:methodology|methods?|materials\s+and\s+methods|approach|proposed\s+(?:method|approach|system|framework|model))\s*$"]),
    ("experimental_setup", [rf"(?i)^\s*{_PREFIX}(?:experimental?\s*(?:setup|design|configuration)|experiments?|implementation\s+details|implementation|dataset|data\s+collection|data\s+preprocessing)\s*$"]),
    ("results", [
        rf"(?i)^\s*{_PREFIX}(?:results?|findings|evaluation|performance|analysis\s+(?:and|&)\s+results?)\s*$",
        rf"(?i)^\s*{_PREFIX}results?\s+(?:and|&)\s+(?:discussion|analysis)\s*$",
    ]),
    ("discussion", [rf"(?i)^\s*{_PREFIX}(?:discussion|limitations?)\s*$"]),
    ("conclusion", [rf"(?i)^\s*{_PREFIX}(?:conclusions?|summary|concluding\s+remarks?)\s*$"]),
    ("future_work", [rf"(?i)^\s*{_PREFIX}(?:future\s+work|future\s+directions?|limitations?\s+(?:and|&)\s+future)\s*$"]),
    ("acknowledgments", [rf"(?i)^\s*{_PREFIX}(?:acknowledgm?ents?|funding|financial\s+support|conflicts?\s+of\s+interest|competing\s+interests?|data\s+availability(?:\s+statement)?|author\s+contributions?)\s*$"]),
    ("references", [rf"(?i)^\s*{_PREFIX}(?:references|reference|bibliography)\s*$"]),
]


def _match_section_type(line: str) -> str | None:
    """Try to match a line against known section heading patterns."""
    for section_type, patterns in SECTION_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, line):
                return section_type

    # Spaceless fallback
    spaceless = re.sub(r'\s+', '', line).lower()
    sp_prefix = r"^(?:(?:[ivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?"
    sp_map = {
        "abstract": [r"^abstract$"],
        "keywords": [r"^keywords?:?", r"^indexterms?:?"],
        "introduction": [rf"{sp_prefix}introduction$"],
        "literature_review": [rf"{sp_prefix}(?:literaturereview|relatedwork|previouswork|background|priorwork)$"],
        "methodology": [rf"{sp_prefix}(?:methodology|methods?|materialsandmethods|approach|proposed(?:method|approach|system|framework|model))$"],
        "experimental_setup": [rf"{sp_prefix}(?:experimental(?:setup|design|configuration)|experiments?|implementationdetails|implementation|dataset|datacollection|datapreprocessing)$"],
        "results": [rf"{sp_prefix}(?:results?|findings|evaluation|performance|analysis(?:and|&)results?)$"],
        "discussion": [rf"{sp_prefix}(?:discussion|limitations?)$"],
        "conclusion": [rf"{sp_prefix}(?:conclusions?|summary|concludingremarks?)$"],
        "future_work": [rf"{sp_prefix}(?:futurework|futuredirections?|limitations?(?:and|&)future)$"],
        "acknowledgments": [rf"{sp_prefix}(?:acknowledgm?ents?|funding|financialsupport|conflicts?ofinterest|competinginterests?|dataavailability(?:statement)?|authorcontributions?)$"],
        "references": [rf"{sp_prefix}(?:references|reference|bibliography)$"],
    }
    for section_type, patterns in sp_map.items():
        for pattern in patterns:
            if re.search(pattern, spaceless):
                return section_type
    return None


def classify_sections(text_or_data) -> dict:
    """Classify document content into academic paper sections.

    Accepts EITHER:
      - A string (legacy mode: raw text from document_parser)
      - A dict with "elements" key (new spatial mode from document_parser)

    Returns:
    {
        "title": "...",
        "authors": "...",
        "sections": [
            {"type": "abstract", "heading": "Abstract", "content": "..."},
            {"type": "introduction", "heading": "Introduction", "content": "...", "page_range": [2, 3]},
            ...
        ],
        "author_elements": [...]  # Structured author data for AuthorAgent
    }
    """
    # ─── Dispatch: new spatial mode vs legacy text mode ───
    if isinstance(text_or_data, dict) and "elements" in text_or_data:
        return _classify_from_elements(text_or_data)
    else:
        # Legacy fallback: parse raw text
        return _classify_from_text(str(text_or_data))


def _classify_from_elements(data: dict) -> dict:
    """Classify using the new spatial element list from DocumentParser."""
    elements = data.get("elements", [])

    title = ""
    authors_text_parts = []
    author_elements = []  # Structured: [{type, text, page, bbox}, ...]
    sections = []
    current_section = None
    current_content_lines = []
    current_heading = ""
    current_pages = set()

    for el in elements:
        el_type = el.get("type", PARAGRAPH)
        text = el.get("text", "").strip()
        page = el.get("page", 1)

        # ── Title ──
        if el_type == TITLE:
            title = text
            continue

        # ── Author zone elements ──
        if el_type in (AUTHOR, AFFILIATION, EMAIL, ORCID):
            author_elements.append({
                "type": el_type.lower(),
                "content": text,
                "page": page,
                "bbox": el.get("bbox"),
            })
            authors_text_parts.append(text)
            continue

        # ── Section heading ──
        if el_type == SECTION:
            # Save previous section. Always appended once a heading was
            # seen, even with empty content -- a heading immediately
            # followed by another heading (no body paragraphs arrived in
            # between, e.g. two headings sharing a page with a stray blank
            # line, or a heading whose sole sentence got captured as part
            # of the heading match itself) used to silently vanish here,
            # heading and all, rather than surface as an empty section --
            # matching the more permissive, unconditional-append behavior
            # document_ir.py's to_classified_dict already uses.
            if current_section:
                content = "\n".join(current_content_lines).strip()
                sections.append({
                    "type": current_section,
                    "heading": current_heading,
                    "content": content,
                    "page_range": sorted(current_pages) if current_pages else [],
                })

            current_section = el.get("section_type", "other")
            current_heading = text
            current_content_lines = []
            current_pages = {page}
            continue

        # ── Skip consumed captions and media markers ──
        if el_type in (FIGURE_CAPTION, TABLE_CAPTION, FIGURE, TABLE):
            continue

        # ── Equation elements ──
        if el_type == EQUATION:
            # Include equation reference in current section's flow
            if current_section:
                current_content_lines.append(text)
                current_pages.add(page)
            continue

        # ── Default: paragraph text ──
        if text:
            if current_section:
                current_content_lines.append(text)
                current_pages.add(page)
            elif not title:
                # Pre-heading text on page 1 with no title found yet
                title = text

    # Save last section — same unconditional-append as above, including
    # when current_content_lines is empty (a document's final heading has
    # no other heading after it to trigger the mid-loop save path).
    if current_section:
        content = "\n".join(current_content_lines).strip()
        sections.append({
            "type": current_section,
            "heading": current_heading,
            "content": content,
            "page_range": sorted(current_pages) if current_pages else [],
        })

    # If no sections detected, put remaining text in a single section
    if not sections:
        remaining_text = "\n".join(
            e.get("text", "") for e in elements
            if e.get("type") == PARAGRAPH and e.get("text")
        ).strip()
        if remaining_text:
            all_pages = sorted(list(set(e.get("page") for e in elements if e.get("page"))))
            sections.append({
                "type": "other",
                "heading": "Content",
                "content": remaining_text,
                "page_range": all_pages,
            })

    # Extract keywords from abstract if embedded
    _extract_embedded_keywords(sections)

    authors_raw = "\n".join(authors_text_parts)

    logger.info(f"Classified {len(sections)} sections from {len(elements)} elements")

    return {
        "title": title,
        "authors": authors_raw,
        "sections": sections,
        "author_elements": author_elements,
    }


def _classify_from_text(text: str) -> dict:
    """Legacy text-based classification (fallback for non-PDF inputs)."""
    lines = text.split("\n")

    # Extract title
    title, title_end = _extract_title(lines)

    # Extract authors block
    authors, authors_end = _extract_authors_block(lines, title_end)

    # Scan for section headings
    sections = []
    current_section = None
    current_content_lines = []
    current_heading = ""

    for i in range(authors_end, len(lines)):
        line = lines[i]
        stripped = line.strip()

        section_type = _match_section_type(stripped)

        if section_type:
            if current_section:
                content = "\n".join(current_content_lines).strip()
                sections.append({
                    "type": current_section,
                    "heading": current_heading,
                    "content": content,
                })
            current_section = section_type
            current_heading = stripped
            current_content_lines = []
        else:
            current_content_lines.append(line)

    # Save last section
    if current_section:
        content = "\n".join(current_content_lines).strip()
        sections.append({
            "type": current_section,
            "heading": current_heading,
            "content": content,
        })

    if not sections:
        remaining = "\n".join(lines[authors_end:]).strip()
        if remaining:
            sections.append({
                "type": "other",
                "heading": "Content",
                "content": remaining,
            })

    _extract_embedded_keywords(sections)

    logger.info(f"Classified {len(sections)} sections from text ({len(text)} chars)")

    return {
        "title": title,
        "authors": authors,
        "sections": sections,
    }


def _extract_embedded_keywords(sections: list):
    """Extract keywords embedded in the abstract section."""
    for sec in sections:
        if sec["type"] == "abstract":
            kw_match = re.search(
                r"(?i)(?:keywords?|index\s+terms?)[\s]*[:\-—]\s*(.+?)(?:\n\n|\Z)",
                sec["content"],
                re.DOTALL,
            )
            if kw_match:
                kw_text = kw_match.group(1).strip()
                sec["content"] = sec["content"][:kw_match.start()].strip()
                has_kw = any(s["type"] == "keywords" for s in sections)
                if not has_kw:
                    idx = sections.index(sec) + 1
                    sections.insert(idx, {
                        "type": "keywords",
                        "heading": "Keywords",
                        "content": kw_text,
                    })


def _extract_title(lines: list[str]) -> tuple[str, int]:
    """Extract paper title from the first few lines."""
    title_lines = []
    title_end = 0

    for i, line in enumerate(lines[:20]):
        stripped = line.strip()
        if not stripped:
            if title_lines:
                title_end = i
                break
            continue

        if re.search(r"@|department|university|institute|college|email|orcid", stripped, re.IGNORECASE):
            title_end = i
            break

        if _match_section_type(stripped):
            title_end = i
            break

        if len(title_lines) < 3:
            title_lines.append(stripped)
        else:
            title_end = i
            break

    return " ".join(title_lines), title_end


def _extract_authors_block(lines: list[str], start: int) -> tuple[str, int]:
    """Extract the author information block."""
    author_lines = []
    end = start

    for i in range(start, min(start + 30, len(lines))):
        stripped = lines[i].strip()
        if not stripped:
            if author_lines:
                end = i
                continue
            continue

        if _match_section_type(stripped):
            end = i
            break

        is_author_content = bool(re.search(
            r"@|department|university|institute|college|email|orcid|author|\d{4}-\d{4}",
            stripped, re.IGNORECASE
        ))

        if is_author_content or (not author_lines and len(stripped) < 80):
            author_lines.append(stripped)
            end = i + 1
        elif author_lines and len(stripped) < 100:
            author_lines.append(stripped)
            end = i + 1
        else:
            break

    return "\n".join(author_lines), end


# Section type to display name mapping
SECTION_DISPLAY_NAMES = {
    "abstract": "Abstract",
    "keywords": "Keywords",
    "introduction": "Introduction",
    "literature_review": "Literature Review",
    "methodology": "Methodology",
    "experimental_setup": "Experimental Setup",
    "results": "Results",
    "discussion": "Discussion",
    "conclusion": "Conclusion",
    "future_work": "Future Work",
    "acknowledgments": "Acknowledgments",
    "references": "References",
    "other": "Other",
}
