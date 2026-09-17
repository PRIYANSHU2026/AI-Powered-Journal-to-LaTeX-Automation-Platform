"""Intelligent Document Parser using PyMuPDF — outputs canonical DocumentIR.

Implements the IEEE Reconstruction Pipeline:
  Step 1 — Extract every element independently with spatial metadata (type, page, bbox, font)
  Step 2 — Build reading order using page → Y → X (with two-column detection)
  Step 3 — Build relationships (figure↔caption, table↔caption, author↔affiliation)
  Step 4 — Populate DocumentIR with unique IDs and completeness audit
"""

import logging
import re
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

from app.models.document_ir import (
    DocumentIR, BoundingBox, ExtractionAudit,
    AuthorElement, ParagraphElement, SectionElement,
    FigureElement, TableElement, EquationElement,
    ReferenceElement, CaptionElement,
)
from app.services import heading_hierarchy

logger = logging.getLogger(__name__)

# ─── Element type constants (internal, for classification) ──────────────────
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
_CAPTION_CONTINUATION = "_CAPTION_CONTINUATION"  # internal: block merged into a caption, drop it

# ─── Section heading patterns ───────────────────────────────────────────────
_PREFIX = r"(?:(?:[IVXivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?\s*"

_HEADING_PATTERNS = [
    ("abstract", [r"(?i)^\s*abstract\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("keywords", [r"(?i)^\s*keywords?\b\s*(?:[:\-—\.]\s*)?(.*)", r"(?i)^\s*index\s+terms?\b\s*(?:[:\-—\.]\s*)?(.*)", r"(?i)^\s*key\s*words?\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("introduction", [rf"(?i)^\s*{_PREFIX}introduction\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("literature_review", [rf"(?i)^\s*{_PREFIX}(?:literature\s+review|related\s+works?|previous\s+works?|background|prior\s+works?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    # "methodolog(y|ies)" must precede "method" in the proposed-* group: the
    # alternation is ordered, so "method" matched "Proposed Methodology"
    # first and the trailing \b then failed against the "o", leaving a real
    # methodology section uncategorized.
    ("methodology", [rf"(?i)^\s*{_PREFIX}(?:methodology|methods?|materials\s+and\s+methods|approach|proposed\s+(?:methodolog(?:y|ies)|method|approach|system|framework|model))\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("experimental_setup", [rf"(?i)^\s*{_PREFIX}(?:experimental?(?!\s+(?:results?|findings))\s*(?:setup|design|configuration|details?|procedures?|section|methods?|work)?|experiments?|implementation\s+details|implementation|dataset|data\s+collection|data\s+preprocessing)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("results", [
        rf"(?i)^\s*{_PREFIX}(?:results?|findings|evaluation|performance|analysis\s+(?:and|&)\s+results?)\b\s*(?:[:\-—\.]\s*)?(.*)",
        rf"(?i)^\s*{_PREFIX}results?\s+(?:and|&)\s+(?:discussion|analysis)\b\s*(?:[:\-—\.]\s*)?(.*)",
    ]),
    ("discussion", [rf"(?i)^\s*{_PREFIX}(?:discussion|limitations?(?!\s*(?:and|&)\s*future))\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("conclusion", [rf"(?i)^\s*{_PREFIX}(?:conclusions?|summary|concluding\s+remarks?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("future_work", [rf"(?i)^\s*{_PREFIX}(?:future\s+work|future\s+directions?|limitations?\s+(?:and|&)\s+future)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("acknowledgments", [rf"(?i)^\s*{_PREFIX}(?:acknowledge?ments?|funding|financial\s+support|conflicts?\s+of\s+interest|competing\s+interests?|data\s+availability(?:\s+statement)?|author\s+contributions?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("references", [
        rf"(?i)^\s*{_PREFIX}(?:references|bibliography)\b\s*(?:[:\-—\.]\s*)?(.*)",
        rf"(?i)^\s*{_PREFIX}reference\s*(?:[:\-—\.]\s*)?()$",
    ]),
]


# ─── Abstract contamination filtering ───────────────────────────────────────
# A stray, SHORT author/affiliation fragment can leak into the paragraph
# stream right where the abstract is being accumulated. Both patterns below
# are only ever applied under a strict length gate (see
# _is_abstract_contamination_fragment) — a genuine abstract paragraph runs
# ~150-250 words and may legitimately mention "university"/"institute"/etc.
# as ordinary English (e.g. "we surveyed students at a public university");
# the length gate is what stops a keyword match from nuking an entire real
# paragraph, while still catching an actual short leaked fragment like
# "Dept. of X" or "University of Y".
_affiliation_leak_re = re.compile(r'(?i)\bdept\.?\b|\bdepartment\b|\buniversity\b|\binstitute\b|\bcollege\b|\bschool of\b|@\S+\.\S+')
# A PDF's affiliation block often splits across several text blocks
# ("...Institute of Science and" / "Technology, Bengaluru, India"), so a
# leaked continuation fragment can dodge the keyword pattern above entirely.
# Real abstract sentences are essentially never this short; a bare
# "Place, Place, Place" fragment is exactly what a split affiliation tail
# looks like — reject it unless it's the sentence that opens the abstract.
_place_fragment_re = re.compile(r'^[A-Z][\w.\'\-]*(?:\s+[A-Z][\w.\'\-]*)*(?:,\s*[A-Z][\w.\'\-]*(?:\s+[A-Z][\w.\'\-]*)*){1,3}$')

_ABSTRACT_FRAGMENT_MAX_LEN = 60


def _is_abstract_contamination_fragment(text: str, is_opening_paragraph: bool) -> bool:
    """True if `text` looks like a short leaked affiliation/place fragment
    while accumulating an abstract — never a genuine abstract paragraph.

    Both checks are gated on length: a real full abstract paragraph must
    never be dropped wholesale just because it happens to contain a word
    like "university" somewhere in it.
    """
    if len(text) >= _ABSTRACT_FRAGMENT_MAX_LEN:
        return False
    if _affiliation_leak_re.search(text):
        return True
    if not is_opening_paragraph and _place_fragment_re.match(text):
        return True
    return False


def _extract_numbering(text: str) -> str:
    """Extract a leading digit-dotted numbering prefix ("5", "5.7", "5.7.1")
    from a heading's raw text, for hierarchy-level computation (see
    app.services.heading_hierarchy). Roman numerals aren't captured — papers
    essentially never nest roman-numeral subsections further (digit schemes
    like "5.1" are used for that), so an un-numbered or roman-numbered
    heading correctly defaults to top level.
    """
    m = re.match(r'^(\d+(?:\.\d+)*)\.?\s+\S', text.strip())
    return m.group(1) if m else ""


def _match_heading(text: str) -> tuple[str, str] | None:
    """Match text against known section heading patterns. Returns (section_type, remainder_text) or None."""
    stripped = text.strip()
    for section_type, patterns in _HEADING_PATTERNS:
        for pattern in patterns:
            # re.DOTALL: when a heading and its body share one PyMuPDF block
            # with no blank-line separator (common for two-column PDFs,
            # e.g. "Abstract—This paper...\n<rest of the abstract>"),
            # `(.*)` must span the embedded newlines to capture the WHOLE
            # remainder — otherwise only the first line becomes real
            # paragraph content and the rest is silently stranded in the
            # section's heading text, never rendered.
            m = re.search(pattern, stripped, re.DOTALL)
            if m:
                return section_type, m.group(1).strip()

    # Spaceless fallback (e.g. "I N T R O D U C T I O N")
    spaceless = re.sub(r'\s+', '', stripped).lower()
    sp_prefix = r"^(?:(?:[ivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?"
    sp_map = {
        "abstract": [r"^abstract$"],
        "keywords": [r"^keywords?:?", r"^indexterms?:?"],
        "introduction": [rf"{sp_prefix}introduction$"],
        # Plurals must be allowed here exactly as the spaced patterns above
        # allow them ("related\s+works?"). IEEE small-caps renders a heading
        # as "P REVIOUS WORKS" (the capital is its own glyph run), which only
        # ever reaches this spaceless fallback -- and "previouswork$" cannot
        # match "previousworks", so a real Previous Works section came back
        # uncategorized and lost its type entirely.
        "literature_review": [rf"{sp_prefix}(?:literaturereviews?|relatedworks?|previousworks?|background|priorworks?)$"],
        "methodology": [rf"{sp_prefix}(?:methodology|methods?|materialsandmethods|approach|proposed(?:methodolog(?:y|ies)|method|approach|system|framework|model))$"],
        "experimental_setup": [rf"{sp_prefix}(?:experimental(?:setup|design|configuration)|experiments?|implementationdetails|implementation|dataset|datacollection|datapreprocessing)$"],
        # "results?\s+(?:and|&)\s+(?:discussion|analysis)" exists in the
        # spaced patterns but had no spaceless twin, so the extremely common
        # small-caps "R ESULTS AND D ISCUSSION" matched nothing at all.
        "results": [rf"{sp_prefix}(?:results?|findings|evaluation|performance|analysis(?:and|&)results?|results?(?:and|&)(?:discussion|analysis))$"],
        "discussion": [rf"{sp_prefix}(?:discussion|limitations?)$"],
        "conclusion": [rf"{sp_prefix}(?:conclusions?|summary|concludingremarks?)$"],
        "future_work": [rf"{sp_prefix}(?:futurework|futuredirections?|limitations?(?:and|&)future)$"],
        "acknowledgments": [rf"{sp_prefix}(?:acknowledge?ments?|funding|financialsupport|conflicts?ofinterest|competinginterests?|dataavailability(?:statement)?|authorcontributions?)$"],
        "references": [rf"{sp_prefix}(?:references|reference|bibliography)$"],
    }
    for section_type, patterns in sp_map.items():
        for pattern in patterns:
            if re.search(pattern, spaceless):
                return section_type, ""
    return None


# Strong signals that a block belongs to the author/affiliation zone rather
# than the title or body.
_AUTHOR_ZONE_RE = re.compile(
    r"@\S+\.\S+|orcid|0000-\d{4}|department|\bdept\.?|university|institute"
    r"|college|school of"
    # Organisation names sit in the author grid next to each person and are
    # Title Case with no connective, so nothing else distinguishes them from
    # a name ("Mifos Initiative" was recorded as a co-author six times).
    r"|initiative|foundation|laborator|\blabs?\b|\binc\b|\bltd\b|\bcorp"
    r"|organi[sz]ation|society|association|consortium",
    re.IGNORECASE,
)


def _is_author_zone_text(text: str) -> bool:
    return bool(_AUTHOR_ZONE_RE.search(text or ""))


# The only section types that can legitimately appear directly after a title.
# Used when deciding whether a same-font block continues the title or ends it.
_TITLE_TERMINATING_SECTIONS = frozenset(
    {"abstract", "keywords", "introduction", "references"}
)


# Lowercase connectives never appear inside a person's name but are the norm
# in a department or institute name.
_NON_NAME_CONNECTIVE_RE = re.compile(
    r"\b(?:and|of|for|the|in|with|on|at)\b", re.IGNORECASE
)


def _is_probable_person_name(text: str) -> bool:
    """Stricter companion to heading_hierarchy.looks_like_person_name, for the
    stray-recovery path only.

    That path sees affiliation FRAGMENTS left over when a multi-column author
    grid is split across blocks -- "Intelligence and Machine Learning",
    "Technology, Bengaluru, India", "Science and Engineering". They are Title
    Case and so pass the generic check, then get rendered inside the paper's
    author block as if they were people.
    """
    # Test the cleaned form: a trailing "  2" would otherwise inflate the
    # token count and trip the lettered-subsection rule below, throwing away
    # a real author ("S. Ambareesh  2").
    t = _clean_author_name(text)
    if not t or "," in t:
        return False
    if _is_author_zone_text(t):
        return False
    if _NON_NAME_CONNECTIVE_RE.search(t):
        return False
    # URLs, emails and "journal homepage:" banners on a published PDF's
    # first page are not people.
    if any(mark in t.lower() for mark in (":", "/", "www.", "@")):
        return False
    tokens = t.split()
    # A lettered subsection heading ("B. Non-IID Challenge") looks exactly
    # like an initial followed by a surname. Real initials come with a short
    # name ("S. Ambareesh"), so only reject the longer form.
    if len(tokens) > 2 and re.fullmatch(r"[A-Z]\.", tokens[0]):
        return False
    return 1 < len(tokens) <= 5


# Affiliation markers a PDF renders as superscripts next to an author's name.
# They arrive merged into the name's text run ("Himanshu Tiwari   4"), and
# would otherwise be typeset as part of the name itself in the output.
_AFFIL_MARKER_RE = re.compile(r"[\s,]*[0-9¹²³⁰-⁹*†‡§¶]+\s*$")
# The same markers also appear BEFORE the name ("3 Himanshu Tiwari").
_AFFIL_MARKER_LEAD_RE = re.compile(r"^[0-9¹²³⁰-⁹*†‡§¶]+[\s,]*")


def _clean_author_name(name: str) -> str:
    """Strip affiliation markers from either end of an author name, keeping
    the name itself intact. Never returns empty -- if stripping would erase
    everything the original is kept."""
    cleaned = (name or "").strip()
    cleaned = _AFFIL_MARKER_LEAD_RE.sub("", cleaned)
    cleaned = _AFFIL_MARKER_RE.sub("", cleaned).strip()
    return cleaned or (name or "").strip()


def _block_font_info(block: dict) -> tuple[float, bool]:
    """Extract the dominant font size and boldness from a PyMuPDF block dict."""
    sizes = []
    bold_count = 0
    total_spans = 0
    for line in block.get("lines", []):
        for span in line.get("spans", []):
            size = span.get("size", 10)
            sizes.append(size)
            total_spans += 1
            flags = span.get("flags", 0)
            if flags & 2 ** 4:  # bold flag
                bold_count += 1
    avg_size = sum(sizes) / len(sizes) if sizes else 10.0
    is_bold = bold_count > total_spans / 2 if total_spans > 0 else False
    return avg_size, is_bold


def _block_has_italic(block: dict) -> bool:
    """Check if a block contains italic text."""
    for line in block.get("lines", []):
        for span in line.get("spans", []):
            flags = span.get("flags", 0)
            if flags & 2 ** 1:  # italic flag
                return True
    return False


def _block_text(block: dict) -> str:
    """Extract text from a PyMuPDF block dict, joining lines."""
    text_parts = []
    for line in block.get("lines", []):
        line_text = ""
        for span in line.get("spans", []):
            line_text += span.get("text", "") + " "
        text_parts.append(line_text.strip())
    return "\n".join(text_parts).strip()


def _is_figure_caption(text: str) -> bool:
    return bool(re.search(r'(?i)^fig(?:ure)?[\s.:\-]*\d+', text.strip()))


def _is_table_caption(text: str) -> bool:
    return bool(re.search(r'(?i)^table[\s.:\-]*[IVXLCDM\d]+', text.strip()))


def _merge_caption_continuation(
    elements_for_class: list, start_idx: int, page: int, first_text: str, first_bbox: list
) -> tuple[str, list]:
    """Merge immediately-following blocks that continue a caption split across
    multiple PyMuPDF text blocks (common for long figure/table captions), so
    the full caption is captured instead of just its first line/block —
    otherwise the rest silently reappears elsewhere as a stray paragraph.
    """
    merged_text = first_text
    bbox = list(first_bbox)
    idx = start_idx + 1
    while idx < len(elements_for_class):
        nxt = elements_for_class[idx]
        if nxt["page"] != page or nxt["type"] != PARAGRAPH:
            break
        nxt_text = nxt.get("text", "").strip()
        if not nxt_text:
            idx += 1
            continue
        if _is_figure_caption(nxt_text) or _is_table_caption(nxt_text) or _match_heading(nxt_text):
            break
        nxt_bbox = nxt["bbox"]
        gap = nxt_bbox[1] - bbox[3]
        horiz_overlap = not (nxt_bbox[2] < bbox[0] or nxt_bbox[0] > bbox[2])
        if gap < -2 or gap > 18 or not horiz_overlap:
            break
        merged_text += " " + nxt_text
        bbox[0] = min(bbox[0], nxt_bbox[0])
        bbox[2] = max(bbox[2], nxt_bbox[2])
        bbox[3] = max(bbox[3], nxt_bbox[3])
        nxt["type"] = _CAPTION_CONTINUATION
        idx += 1
    return merged_text, bbox


_EQUATION_MATH_CHARS = "=+*/^∑∏∫∞≤≥≠≈±×÷<>∂∇√∝∀∃∅∪∩⊆⊂∈∉∧∨¬⇒⇔∘‖⟨⟩−αβγδεζηθικλμνξπρστυφχψω"


def _is_equation_block(text: str) -> bool:
    """Detect if a text block is a display equation."""
    stripped = text.strip()
    if not stripped:
        return False

    # Equations are short expressions, not paragraphs of prose. Reject
    # anything that reads like normal sentences before checking math cues —
    # otherwise a body paragraph that happens to end in a citation like
    # "...in their studies (3)" gets misread as an equation. The word-count
    # bar is a little generous because formal/professional derivations often
    # mix connective words ("subject to", "such that", "where") into an
    # otherwise-numbered equation line.
    word_count = len(stripped.split())
    sentence_enders = len(re.findall(r'[.!?](?:\s|$)', stripped))
    if word_count > 28 or sentence_enders > 1:
        return False

    has_number = bool(re.search(r'\(\d+[a-zA-Z]?\)$|\[\d+[a-zA-Z]?\]$', stripped))
    # A bare ASCII hyphen is deliberately excluded — hyphenated words
    # ("state-of-the-art") are common prose and would trip this on their own
    # (the Unicode minus sign "−" is included, since prose never uses it).
    # Beyond plain operators, this also covers Greek letters and calculus/set
    # symbols, since PDF text extraction renders real math using them
    # directly rather than as LaTeX commands.
    math_char_count = sum(1 for ch in stripped if ch in _EQUATION_MATH_CHARS)
    has_math = math_char_count > 0
    # Math-typeset PDFs commonly render variables using the Unicode
    # "Mathematical Alphanumeric Symbols" block (e.g. 𝑥, 𝛼) instead of plain
    # Latin/Greek letters — a strong, prose-proof equation signal.
    has_math_alphanumeric = bool(re.search(r'[\U0001D400-\U0001D7FF]', stripped))
    has_commands = bool(re.search(r'\\[a-zA-Z]+', stripped))
    math_density = sum(not c.isalnum() and not c.isspace() for c in stripped) / max(len(stripped), 1)

    if has_number and (has_math or has_math_alphanumeric):
        return True
    if has_commands and math_density > 0.15 and stripped.count('\n') < 4:
        return True
    # Many equations — especially in informal derivations — are never
    # numbered at all. A short block with several distinct math operators is
    # still a safe, prose-proof signal even without a trailing "(N)": real
    # prose essentially never carries two or more of these in under ~10 words
    # (e.g. "p < 0.05" alone has only one and is correctly left alone).
    if word_count <= 10 and (math_char_count >= 2 or has_math_alphanumeric):
        return True
    return False



def _detect_two_column(elements: list[dict], page_width: float) -> bool:
    """Detect if the page uses a two-column layout."""
    midpoint = page_width / 2
    left_count = 0
    right_count = 0
    for el in elements:
        bbox = el.get("bbox")
        if bbox:
            center_x = (bbox[0] + bbox[2]) / 2
            if center_x < midpoint - 20:
                left_count += 1
            elif center_x > midpoint + 20:
                right_count += 1
    return left_count > 3 and right_count > 3


def _reading_order_key(element: dict, page_width: float, is_two_col: bool):
    """Generate a sort key for reading order: page → column → y → x."""
    page = element.get("page", 0)
    bbox = element.get("bbox", [0, 0, 0, 0])
    x0, y0 = bbox[0], bbox[1]

    if is_two_col:
        midpoint = page_width / 2
        center_x = (bbox[0] + bbox[2]) / 2
        width = bbox[2] - bbox[0]
        if width > page_width * 0.6:
            col = -1
        elif center_x < midpoint:
            col = 0
        else:
            col = 1
        return (page, col, y0, x0)
    else:
        return (page, 0, y0, x0)


def _geometric_distance(bbox1: list, bbox2: list) -> float:
    """Calculate vertical distance between two bboxes."""
    if not bbox1 or not bbox2:
        return float('inf')
    cy1 = (bbox1[1] + bbox1[3]) / 2
    cy2 = (bbox2[1] + bbox2[3]) / 2
    return abs(cy1 - cy2)


def _bbox_overlap_ratio(inner: list, outer: list) -> float:
    """Fraction of `inner`'s area contained within `outer`."""
    if not inner or not outer:
        return 0.0
    ix0, iy0, ix1, iy1 = inner
    ox0, oy0, ox1, oy1 = outer
    cx0, cy0 = max(ix0, ox0), max(iy0, oy0)
    cx1, cy1 = min(ix1, ox1), min(iy1, oy1)
    if cx1 <= cx0 or cy1 <= cy0:
        return 0.0
    inter = (cx1 - cx0) * (cy1 - cy0)
    inner_area = max((ix1 - ix0) * (iy1 - iy0), 1e-6)
    return inter / inner_area


class DocumentParser:
    """Extracts structured layout and elements from academic PDFs into DocumentIR."""

    def __init__(self):
        pass

    def parse_pdf(self, pdf_path: str) -> dict:
        """Parse a PDF — returns legacy dict format for backward compatibility.
        
        Internally delegates to parse_pdf_to_ir() and converts the result.
        """
        ir = self.parse_pdf_to_ir(pdf_path)
        
        # Convert to legacy format
        classified = ir.to_classified_dict()
        
        # Build legacy figures with bytes for upload_service image saving
        legacy_figures = []
        for fig in ir.figures:
            fig_dict = {
                "id": fig.id,
                "page": fig.page,
                "bbox": [fig.bbox.x0, fig.bbox.y0, fig.bbox.x1, fig.bbox.y1] if fig.bbox else [0, 0, 0, 0],
                "y0": fig.bbox.y0 if fig.bbox else 0,
                "width": fig.image_width,
                "height": fig.image_height,
                "ext": fig.image_ext,
                "caption": fig.caption,
            }
            if fig.image_bytes:
                fig_dict["bytes"] = fig.image_bytes
            legacy_figures.append(fig_dict)
        
        # Build legacy tables
        legacy_tables = []
        for tbl in ir.tables:
            legacy_tables.append({
                "id": tbl.id,
                "headers": tbl.headers,
                "rows": tbl.rows,
                "page": tbl.page,
                "bbox": [tbl.bbox.x0, tbl.bbox.y0, tbl.bbox.x1, tbl.bbox.y1] if tbl.bbox else [0, 0, 0, 0],
                "caption": tbl.caption,
            })
        
        # Build legacy equations
        legacy_equations = []
        for eq in ir.equations:
            legacy_equations.append({
                "id": eq.id,
                "latex": eq.latex,
                "page": eq.page,
                "bbox": [eq.bbox.x0, eq.bbox.y0, eq.bbox.x1, eq.bbox.y1] if eq.bbox else [0, 0, 0, 0],
            })
        
        # Build the legacy elements list for section_classifier compatibility
        legacy_elements = []
        for el in ir.get_all_elements_sorted():
            entry = {
                "type": el.type.upper() if el.type != "section" else SECTION,
                "page": el.page,
                "bbox": [el.bbox.x0, el.bbox.y0, el.bbox.x1, el.bbox.y1] if el.bbox else [0, 0, 0, 0],
                "text": getattr(el, 'content', getattr(el, 'heading', getattr(el, 'raw_text', ''))),
                "font_size": el.font_size or 10,
                "is_bold": el.is_bold or False,
            }
            if hasattr(el, 'section_type'):
                entry["section_type"] = el.section_type
            if hasattr(el, 'id'):
                entry["ref_id"] = el.id
            legacy_elements.append(entry)
        
        return {
            "elements": legacy_elements,
            "tables": legacy_tables,
            "figures": legacy_figures,
            "equations": legacy_equations,
            "raw_text": ir.raw_text,
            "page_widths": [0] * ir.total_pages,  # Approximation
            "is_two_column": ir.is_two_column,
            "document_ir": ir,  # Attach the full IR for new pipeline consumers
        }

    def parse_pdf_to_ir(self, pdf_path: str) -> DocumentIR:
        """Parse a PDF into a full DocumentIR with unique IDs and audit.
        
        This is the primary method for the new pipeline.
        """
        doc = fitz.open(pdf_path)
        filename = Path(pdf_path).name

        ir = DocumentIR(
            source_filename=filename,
            source_type="pdf",
            total_pages=len(doc),
        )

        # Internal working lists
        elements = []       # All spatially-tagged elements (pre-classification)
        page_widths = []

        # Counters for unique IDs
        counters = {
            "paragraph": 0, "section": 0, "figure": 0,
            "table": 0, "equation": 0, "reference": 0,
            "author": 0, "caption": 0,
        }

        for page_num in range(len(doc)):
            try:
                page = doc[page_num]
                page_width = page.rect.width
                page_widths.append(page_width)

                # Accepted tables on this page (post-heuristic-filter, already in
                # ir.tables) — used to exclude their cell text from Step 1c below,
                # so a table's own header/data cells never also become standalone
                # PARAGRAPH elements that then get mistaken for headings. Only
                # ACCEPTED tables are used here — a page.find_tables() candidate
                # our own heuristics rejected (often a false-positive on a
                # numbered list or multi-column prose) must not have its text
                # excluded, or real prose would be silently dropped.
                page_table_bboxes: list[list[float]] = []

                # ─── Step 1a: Extract Tables ───
                if hasattr(page, "find_tables"):
                    page_tables = page.find_tables()
                    for i, tab in enumerate(page_tables.tables):
                        table_data = tab.extract()
                        cleaned_rows = []
                        for row in table_data:
                            if any(cell and str(cell).strip() for cell in row):
                                cleaned_rows.append([str(c).strip() if c else "" for c in row])

                        if len(cleaned_rows) > 1:
                            # Heuristic filters
                            rows_with_multi_cols = sum(
                                1 for row in cleaned_rows
                                if sum(1 for c in row if c and c.strip()) > 1
                            )
                            if rows_with_multi_cols == 0 or (rows_with_multi_cols / len(cleaned_rows) < 0.25):
                                continue

                            header_populated = [c for c in cleaned_rows[0] if c.strip()]
                            if header_populated:
                                avg_words = sum(len(c.split()) for c in header_populated) / len(header_populated)
                                if avg_words > 8:
                                    continue

                            total_cells = sum(1 for row in cleaned_rows for c in row if c and c.strip())
                            total_words = sum(len(c.split()) for row in cleaned_rows for c in row if c and c.strip())
                            if total_cells > 0 and (total_words / total_cells) > 20:
                                continue

                            counters["table"] += 1
                            table_id = f"table_{counters['table']:03d}"

                            ir.tables.append(TableElement(
                                id=table_id,
                                page=page_num + 1,
                                bbox=BoundingBox(x0=tab.bbox[0], y0=tab.bbox[1], x1=tab.bbox[2], y1=tab.bbox[3]),
                                headers=cleaned_rows[0],
                                rows=cleaned_rows[1:],
                                num_columns=len(cleaned_rows[0]),
                                num_rows=len(cleaned_rows) - 1,
                            ))
                            page_table_bboxes.append(list(tab.bbox))

                            elements.append({
                                "type": TABLE,
                                "page": page_num + 1,
                                "bbox": list(tab.bbox),
                                "text": "",
                                "ref_id": table_id,
                            })

                # ─── Step 1b: Extract Figures/Images ───
                image_list = page.get_images(full=True)
                for img_index, img in enumerate(image_list):
                    xref = img[0]
                    width = img[2]
                    height = img[3]

                    if width > 100 and height > 100:
                        try:
                            base_image = doc.extract_image(xref)
                        except Exception:
                            continue
                        image_bytes = base_image["image"]
                        image_ext = base_image["ext"]

                        img_bbox = [0, 0, width, height]
                        try:
                            rects = page.get_image_rects(xref)
                            if rects:
                                r = rects[0]
                                img_bbox = [r.x0, r.y0, r.x1, r.y1]
                        except Exception:
                            pass

                        counters["figure"] += 1
                        fig_id = f"figure_{counters['figure']:03d}"

                        ir.figures.append(FigureElement(
                            id=fig_id,
                            page=page_num + 1,
                            bbox=BoundingBox(x0=img_bbox[0], y0=img_bbox[1], x1=img_bbox[2], y1=img_bbox[3]),
                            image_width=width,
                            image_height=height,
                            image_ext=image_ext,
                            image_bytes=image_bytes,
                        ))

                        elements.append({
                            "type": FIGURE,
                            "page": page_num + 1,
                            "bbox": img_bbox,
                            "text": "",
                            "ref_id": fig_id,
                        })

                # ─── Step 1c: Extract Text Blocks with font metadata ───
                page_dict = page.get_text("dict")
                for block in page_dict.get("blocks", []):
                    if block.get("type") != 0:
                        continue

                    text = _block_text(block)
                    if not text:
                        continue

                    bbox = list(block.get("bbox", [0, 0, 0, 0]))
                    if page_table_bboxes and any(_bbox_overlap_ratio(bbox, tb) > 0.6 for tb in page_table_bboxes):
                        # This text block's content is already captured
                        # structurally in ir.tables[...].headers/rows —
                        # re-extracting it as a standalone PARAGRAPH lets every
                        # PyMuPDF-split table cell ("Metric", "(WER)", ...)
                        # become its own spurious element that then reaches
                        # heading classification as a fake "section".
                        continue

                    font_size, is_bold = _block_font_info(block)
                    has_italic = _block_has_italic(block)

                    elements.append({
                        "type": PARAGRAPH,
                        "page": page_num + 1,
                        "bbox": bbox,
                        "text": text,
                        "font_size": font_size,
                        "is_bold": is_bold,
                        "has_italic": has_italic,
                    })
            except Exception as e:
                # Same rationale as the classification loop's guard below:
                # a single malformed page (an unusual table structure,
                # a corrupt embedded image, an unexpected font dict) must
                # not wipe out extraction for every OTHER page in the
                # document -- previously it did, since any exception here
                # propagates out of parse_pdf_to_ir entirely, and
                # upload_service.py's handler for that discards ALL
                # structure, degrading the whole document to flat,
                # unclassified text.
                logger.warning(f"Skipping page {page_num + 1} during extraction due to error: {e}")
                continue

        doc.close()

        # ─── Step 1.5: Build reading order before classification ───
        # This ensures that author blocks placed at the top visually but extracted last
        # in the PDF stream are correctly classified before the abstract turns off the author zone.
        body_elements = [e for e in elements if e["page"] > 1]
        if not body_elements:
            body_elements = elements
        avg_page_width = sum(page_widths) / len(page_widths) if page_widths else 612
        is_two_col = _detect_two_column(body_elements, avg_page_width)
        ir.is_two_column = is_two_col

        elements.sort(key=lambda e: _reading_order_key(e, avg_page_width, is_two_col))

        # ─── Step 1d: Classify element types ───
        # Process page 1 strictly by Y0 coordinate to handle Title -> Authors -> Abstract flow
        # regardless of column interleaving.
        page1_elements = [e for e in elements if e["page"] == 1 and e.get("text")]
        page1_elements.sort(key=lambda e: (e["bbox"][1], e["bbox"][0]))

        # The flat Y-then-X sort above is deliberate for the title/author zone
        # (an N-column author grid would get scrambled by a naive 2-column
        # key). But many journal templates (e.g. Elsevier's elsarticle) follow
        # that zone with a genuine side-by-side "ARTICLE INFO" / "ABSTRACT"
        # box — a flat Y-sort interleaves those two columns row-by-row,
        # truncating the abstract as soon as the shorter neighboring column
        # ends. From the Abstract heading onward, re-sort using proper
        # column-aware order, scoped to just that region.
        abstract_cutoff_y = None
        for e in page1_elements:
            hm = _match_heading(e["text"])
            if hm and hm[0] == "abstract":
                abstract_cutoff_y = e["bbox"][1]
                break
        if abstract_cutoff_y is not None:
            head_zone = [e for e in page1_elements if e["bbox"][1] < abstract_cutoff_y]
            rest_zone = [e for e in page1_elements if e["bbox"][1] >= abstract_cutoff_y]
            # Split into the narrow (columnar) front-matter box itself and
            # whatever full-width content follows it (e.g. the next section
            # heading). _reading_order_key always sorts full-width items
            # first regardless of Y — correct for a figure spanning both
            # columns mid-flow, wrong here since it would otherwise yank a
            # later heading like "1. Introduction" in front of the abstract.
            box_items = [e for e in rest_zone if (e["bbox"][2] - e["bbox"][0]) <= avg_page_width * 0.6]
            wide_items = [e for e in rest_zone if (e["bbox"][2] - e["bbox"][0]) > avg_page_width * 0.6]
            is_two_col_p1 = _detect_two_column(box_items, avg_page_width)
            box_items.sort(key=lambda e: _reading_order_key(e, avg_page_width, is_two_col_p1))
            wide_items.sort(key=lambda e: e["bbox"][1])
            page1_elements = head_zone + box_items + wide_items

        other_elements = [e for e in elements if e["page"] > 1 and e.get("text")]
        
        elements_for_class = page1_elements + other_elements
        
        font_sizes_p1 = [e.get("font_size", 10) for e in page1_elements]
        max_font_p1 = max(font_sizes_p1) if font_sizes_p1 else 14

        # Median body-text font size, used as the baseline for detecting headings
        # that aren't in the known taxonomy (they're visually larger/bolder than this).
        _body_sizes = sorted(e.get("font_size", 10) for e in other_elements) or sorted(e.get("font_size", 10) for e in page1_elements)
        body_font_size = _body_sizes[len(_body_sizes) // 2] if _body_sizes else 10.0

        title_found = False
        in_author_zone = False
        first_heading_found = False
        in_references = False
        # A multi-column author grid repeats shared text once per column, so
        # the same person (or their organisation) is read several times.
        seen_author_names: set[str] = set()

        for class_idx, el in enumerate(elements_for_class):
            try:
                if el["type"] != PARAGRAPH:
                    continue

                text = el["text"]
                font_size = el.get("font_size", 10)
                page = el["page"]

                # ── Title detection ──
                if page == 1 and not title_found and not first_heading_found:
                    if (font_size >= max_font_p1 - 2 or len(text) > 15) and len(text) < 300:
                        el["type"] = TITLE
                        # A title that wraps onto a second or third line is a
                        # SEPARATE block in PyMuPDF's output, so taking only
                        # the first one truncated every multi-line title
                        # mid-phrase ("... : A Machine Learning" with
                        # "Approach to Analyzing Single Mutations" dropped).
                        # Absorb the following blocks while they are still
                        # visually part of the title -- same font size, and
                        # not author/affiliation or heading material.
                        title_parts = [text.strip()]
                        for nxt in elements_for_class[class_idx + 1:]:
                            if nxt.get("type") != PARAGRAPH or nxt.get("page") != 1:
                                break
                            nxt_text = (nxt.get("text") or "").strip()
                            if not nxt_text:
                                break
                            if abs(nxt.get("font_size", 10) - font_size) > 0.6:
                                break
                            if _is_author_zone_text(nxt_text):
                                break
                            # Only a front-matter heading genuinely ends a
                            # title. A continuation line is matched by the
                            # broader patterns purely by accident -- "Approach
                            # to Analyzing Single Mutations" hits the
                            # methodology rule on its leading "Approach" and
                            # was being stolen from the title and turned into
                            # a section. A real section heading is never set
                            # in the title's font size, which is the largest
                            # on the page, so the font check above already
                            # rules those out.
                            nxt_heading = _match_heading(nxt_text)
                            if nxt_heading and nxt_heading[0] in _TITLE_TERMINATING_SECTIONS:
                                break
                            if sum(len(p) for p in title_parts) + len(nxt_text) > 300:
                                break
                            nxt["type"] = TITLE
                            title_parts.append(nxt_text)
                        ir.title = " ".join(title_parts).strip()
                        title_found = True
                        in_author_zone = True
                        continue

                # ── Section heading detection ──
                heading_match = _match_heading(text)
                if heading_match:
                    section_type, remainder = heading_match
                    el["type"] = SECTION
                    el["section_type"] = section_type
                    el["remainder_text"] = remainder
                    el["numbering"] = _extract_numbering(text)
                    first_heading_found = True
                    if section_type == "references":
                        in_references = True
                    continue

                # ── Author zone ──
                # We allow strong author signals (emails, affiliations) on page 1 even if first_heading_found is True,
                # because some multi-column author layouts hang physically lower than the abstract heading.
                is_strong_author = False
                if page == 1 or (page == 2 and not first_heading_found):
                    if re.search(r'@\S+\.\S+', text) and len(text) < 80:
                        is_strong_author = True
                    elif re.search(r'orcid|0000-\d{4}', text, re.IGNORECASE):
                        is_strong_author = True
                    elif re.search(r'department|\bdept\.?|university|institute|college|school of', text, re.IGNORECASE):
                        is_strong_author = True

                if (in_author_zone and not first_heading_found and page == 1) or is_strong_author:
                    subtype = "name"
                    if re.search(r'@\S+\.\S+', text) and len(text) < 80:
                        el["type"] = EMAIL
                        subtype = "email"
                    elif re.search(r'orcid|0000-\d{4}', text, re.IGNORECASE):
                        el["type"] = ORCID
                        subtype = "orcid"
                    elif re.search(r'department|\bdept\.?|university|institute|college|school of', text, re.IGNORECASE):
                        el["type"] = AFFILIATION
                        subtype = "affiliation"
                    elif len(text) < 100:
                        # This used to accept ANY short block here as a
                        # person's name. A multi-column author grid splits one
                        # affiliation across several blocks, and the tail
                        # fragments ("Intelligence and Machine Learning",
                        # "Bengaluru, India") carry none of the keywords the
                        # affiliation test above looks for -- so they landed
                        # in the author list and were typeset as co-authors.
                        if _is_probable_person_name(text):
                            el["type"] = AUTHOR
                            subtype = "name"
                        else:
                            el["type"] = AFFILIATION
                            subtype = "affiliation"
                    else:
                        # If it's a long paragraph, it's probably body text that got mixed in
                        if not is_strong_author:
                            in_author_zone = False
                            el["type"] = PARAGRAPH
                            continue
                        else:
                            el["type"] = AUTHOR

                    author_content = _clean_author_name(text) if subtype == "name" else text
                    if subtype == "name":
                        key = author_content.casefold()
                        if key in seen_author_names:
                            continue
                        seen_author_names.add(key)

                    counters["author"] += 1
                    ir.authors.append(AuthorElement(
                        id=f"author_{counters['author']:03d}",
                        content=author_content,
                        subtype=subtype,
                        page=page,
                        bbox=BoundingBox(x0=el["bbox"][0], y0=el["bbox"][1], x1=el["bbox"][2], y1=el["bbox"][3]),
                        font_size=font_size,
                        is_bold=el.get("is_bold", False),
                    ))
                    continue

                # ── Figure/Table caption detection ──
                if _is_figure_caption(text) or _is_table_caption(text):
                    is_fig_caption = _is_figure_caption(text)
                    el["type"] = FIGURE_CAPTION if is_fig_caption else TABLE_CAPTION
                    counters["caption"] += 1
                    merged_text, merged_bbox = _merge_caption_continuation(
                        elements_for_class, class_idx, page, text, el["bbox"]
                    )
                    ir.captions.append(CaptionElement(
                        id=f"caption_{counters['caption']:03d}",
                        content=merged_text,
                        caption_type="figure" if is_fig_caption else "table",
                        page=page,
                        bbox=BoundingBox(x0=merged_bbox[0], y0=merged_bbox[1], x1=merged_bbox[2], y1=merged_bbox[3]),
                    ))
                    continue

                # ── Equation detection ──
                if _is_equation_block(text):
                    el["type"] = EQUATION
                    counters["equation"] += 1
                    eq_num_match = re.search(r'\((\d+[a-z]?)\)$', text.strip())
                    ir.equations.append(EquationElement(
                        id=f"equation_{counters['equation']:03d}",
                        latex=text,
                        equation_number=eq_num_match.group(1) if eq_num_match else None,
                        page=page,
                        bbox=BoundingBox(x0=el["bbox"][0], y0=el["bbox"][1], x1=el["bbox"][2], y1=el["bbox"][3]),
                    ))
                    continue

                # ── Reference entry detection ──
                if in_references:
                    el["type"] = REFERENCE
                    counters["reference"] += 1
                    ref_num_match = re.match(r'^\[(\d+)\]', text)
                    ir.references.append(ReferenceElement(
                        id=f"reference_{counters['reference']:03d}",
                        raw_text=text,
                        ref_number=ref_num_match.group(1) if ref_num_match else str(counters["reference"]),
                        page=page,
                        bbox=BoundingBox(x0=el["bbox"][0], y0=el["bbox"][1], x1=el["bbox"][2], y1=el["bbox"][3]),
                    ))
                    continue

                # ── Stray author-name recovery ──
                # A bare name that fell through the author-zone check above (e.g.
                # because a complex multi-column author grid scrambled reading
                # order enough that first_heading_found flipped early) is still
                # virtually always an author, never a section heading or body
                # prose — recover it instead of losing it to either.
                if (
                    page <= 2
                    and heading_hierarchy.looks_like_person_name(text)
                    and _is_probable_person_name(text)
                ):
                    recovered_name = _clean_author_name(text)
                    if recovered_name.casefold() in seen_author_names:
                        el["type"] = AUTHOR
                        continue
                    seen_author_names.add(recovered_name.casefold())

                    counters["author"] += 1
                    el["type"] = AUTHOR
                    ir.authors.append(AuthorElement(
                        id=f"author_{counters['author']:03d}",
                        content=recovered_name,
                        subtype="name",
                        page=page,
                        bbox=BoundingBox(x0=el["bbox"][0], y0=el["bbox"][1], x1=el["bbox"][2], y1=el["bbox"][3]),
                        font_size=font_size,
                        is_bold=el.get("is_bold", False),
                    ))
                    continue

                # ── Generic heading fallback ──
                # Catches headings outside the known taxonomy (e.g. "Previous Studies",
                # "Tools and Technologies") by visual prominence, instead of silently
                # merging their content into whatever section came before them.
                # section_type is left None (not "other") so build_section_hierarchy
                # can inherit a real category from its nearest ancestor, or fall back
                # to "uncategorized" — never forced into a generic bucket up front.
                if heading_hierarchy.looks_like_generic_heading(
                    text, is_bold=el.get("is_bold", False), font_size=font_size, body_font_size=body_font_size
                ):
                    el["type"] = SECTION
                    el["section_type"] = None
                    el["remainder_text"] = ""
                    el["numbering"] = _extract_numbering(text)
                    first_heading_found = True
                    continue

                # ── Default: paragraph ──
                el["type"] = PARAGRAPH
            except Exception as e:
                # A single malformed element (unusual font dict, unexpected
                # bbox shape, etc.) must not abort classification for every
                # OTHER element still to come -- previously, any exception
                # anywhere in this loop propagated all the way out of
                # parse_pdf_to_ir, which upload_service.py catches by
                # discarding ALL structure for the entire document and
                # falling back to flat, unclassified text. Skipping just
                # this one element keeps everything else intact.
                logger.warning(f"Skipping element {class_idx} during classification due to error: {e}")
                continue

        # ─── Step 2: Finalize list of elements ───
        # Filter out empty paragraphs and blocks merged into a caption above.
        # Sorting is already handled in Step 1.5.
        elements = [
            e for e in elements
            if e["type"] != _CAPTION_CONTINUATION
            and (e["type"] != PARAGRAPH or e.get("text", "").strip())
        ]

        # ─── Step 3: Build relationships ───
        # 3a: Figure ↔ Figure Caption (geometric proximity)
        figure_captions = [c for c in ir.captions if c.caption_type == "figure"]
        for fig in ir.figures:
            best_caption = None
            best_dist = float('inf')
            for cap in figure_captions:
                if cap.page != fig.page:
                    continue
                fig_bbox = [fig.bbox.x0, fig.bbox.y0, fig.bbox.x1, fig.bbox.y1] if fig.bbox else [0, 0, 0, 0]
                cap_bbox = [cap.bbox.x0, cap.bbox.y0, cap.bbox.x1, cap.bbox.y1] if cap.bbox else [0, 0, 0, 0]
                dist = _geometric_distance(fig_bbox, cap_bbox)
                if dist < best_dist:
                    best_dist = dist
                    best_caption = cap
            if best_caption:
                fig.caption = best_caption.content
                best_caption.linked_element_id = fig.id
            else:
                fig.caption = f"Figure from page {fig.page}"

        # 3b: Table ↔ Table Caption (prefer caption ABOVE table)
        table_captions = [c for c in ir.captions if c.caption_type == "table"]
        for tbl in ir.tables:
            best_caption = None
            best_dist = float('inf')
            for cap in table_captions:
                if cap.page != tbl.page:
                    continue
                cap_bottom = cap.bbox.y1 if cap.bbox else 0
                tbl_top = tbl.bbox.y0 if tbl.bbox else 0
                dist = abs(tbl_top - cap_bottom)
                if dist < best_dist:
                    best_dist = dist
                    best_caption = cap
            if best_caption:
                tbl.caption = best_caption.content
                best_caption.linked_element_id = tbl.id

        # ─── Step 4: Build sections + paragraphs with linkage ───
        current_section_id: Optional[str] = None
        current_section_type: Optional[str] = None
        current_section_seen_texts: set = set()

        order_counter = 0
        for el in elements:
            el_type = el["type"]
            text = el.get("text", "").strip()
            page = el["page"]
            bbox_raw = el.get("bbox", [0, 0, 0, 0])
            bbox = BoundingBox(x0=bbox_raw[0], y0=bbox_raw[1], x1=bbox_raw[2], y1=bbox_raw[3])

            if el_type == SECTION:
                counters["section"] += 1
                sec_id = f"section_{counters['section']:03d}"
                remainder = el.get("remainder_text", "")
                header_text = el["text"]
                if remainder and remainder in el["text"]:
                    header_text = el["text"].replace(remainder, "").strip(" -:—.")

                # Strip a leading roman-numeral/digit numbering prefix (e.g.
                # "III.", "3.2") from the heading — LaTeX's \section already
                # auto-numbers, so keeping the source paper's own numbering
                # would double it up (e.g. "3. II. PREVIOUS WORKS").
                header_text = re.sub(r'^(?:[IVXLC]+\.|\d+(?:\.\d+)*\.?)\s+', '', header_text).strip() or header_text

                sec = SectionElement(
                    id=f"section_{counters['section']:03d}",
                    heading=header_text if header_text else el["text"],
                    section_type=el["section_type"],
                    numbering=el.get("numbering", ""),
                    order=order_counter,
                    page=page,
                    bbox=bbox,
                    font_size=el.get("font_size"),
                    is_bold=el.get("is_bold"),
                )
                ir.sections.append(sec)
                current_section_id = sec.id
                current_section_type = sec.section_type
                current_section_seen_texts = set()
                order_counter += 1

                if remainder:
                    counters["paragraph"] += 1
                    para = ParagraphElement(
                        id=f"paragraph_{counters['paragraph']:03d}",
                        content=remainder,
                        section_id=current_section_id,
                        page=page,
                        bbox=bbox,
                        order=order_counter,
                    )
                    ir.paragraphs.append(para)
                    if current_section_id:
                        sec.content_ids.append(para.id)
                    current_section_seen_texts.add(remainder.strip())
                    order_counter += 1

            elif el_type == PARAGRAPH:
                if not text:
                    continue
                if current_section_type == "abstract":
                    if _is_abstract_contamination_fragment(text, is_opening_paragraph=not current_section_seen_texts):
                        continue
                if text in current_section_seen_texts:
                    # The exact same short fragment repeating in one section
                    # (e.g. an affiliation shared by multiple authors leaking
                    # in twice) is never legitimate — real prose doesn't
                    # repeat a whole paragraph verbatim back to back.
                    continue
                current_section_seen_texts.add(text)
                counters["paragraph"] += 1
                para_id = f"paragraph_{counters['paragraph']:03d}"

                ir.paragraphs.append(ParagraphElement(
                    id=para_id,
                    content=text,
                    section_id=current_section_id,
                    page=page,
                    bbox=bbox,
                    order=order_counter,
                    font_size=el.get("font_size"),
                    is_bold=el.get("is_bold"),
                    has_italic=el.get("has_italic", False),
                ))

                # Link to parent section
                if current_section_id:
                    for sec in ir.sections:
                        if sec.id == current_section_id:
                            sec.content_ids.append(para_id)
                            break
                order_counter += 1

            # Update order for other element types
            elif el_type in (TABLE, FIGURE, EQUATION, REFERENCE,
                            FIGURE_CAPTION, TABLE_CAPTION, TITLE,
                            AUTHOR, AFFILIATION, EMAIL, ORCID):
                order_counter += 1

        # ─── Step 4.5: Build section hierarchy ───
        # Compute level/parent_id from each section's own numbering, and let
        # any section with no recognized category inherit one from its
        # nearest ancestor (never rewriting heading text or reshuffling
        # structure to match a canonical outline).
        ir = heading_hierarchy.build_section_hierarchy(ir)

        # ─── Step 5: Build raw_text fallback ───
        text_parts = [ir.title]
        for a in ir.authors:
            text_parts.append(a.content)
        for el in ir.get_all_elements_sorted():
            if hasattr(el, 'content') and el.content:
                text_parts.append(el.content)
            elif hasattr(el, 'heading') and el.heading:
                text_parts.append(el.heading)
            elif hasattr(el, 'raw_text') and el.raw_text:
                text_parts.append(el.raw_text)
        ir.raw_text = "\n\n".join(t for t in text_parts if t)

        # ─── Step 6: Build extraction audit ───
        ir.audit = ExtractionAudit(
            total_pages=ir.total_pages,
            extracted_pages=ir.total_pages,
            total_paragraphs=counters["paragraph"],
            total_figures=counters["figure"],
            extracted_figures=len(ir.figures),
            total_tables=counters["table"],
            extracted_tables=len(ir.tables),
            total_equations=counters["equation"],
            extracted_equations=len(ir.equations),
            total_authors=counters["author"],
            extracted_authors=len(ir.authors),
            total_references=counters["reference"],
            extracted_references=len(ir.references),
            total_sections=counters["section"],
        )

        logger.info(
            f"Parsed PDF → IR: {len(ir.sections)} sections, {len(ir.paragraphs)} paragraphs, "
            f"{len(ir.tables)} tables, {len(ir.figures)} figures, "
            f"{len(ir.equations)} equations, {len(ir.references)} references, "
            f"two_column={is_two_col}"
        )

        return ir


document_parser = DocumentParser()
