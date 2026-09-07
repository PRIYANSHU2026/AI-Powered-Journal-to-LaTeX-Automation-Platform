"""Structural DOCX Parser — extracts every element with metadata.

Unlike the naive approach of flattening paragraphs to text, this parser
preserves document structure: headings, tables, images, equations, lists,
footnotes, and reading order.
"""

import io
import logging
import os
import re
import uuid
import zipfile
from pathlib import Path
from typing import Optional

from app.models.document_ir import (
    DocumentIR, BoundingBox,
    AuthorElement, ParagraphElement, SectionElement,
    FigureElement, TableElement, EquationElement,
    ReferenceElement, FootnoteElement, ListElement,
    CaptionElement, ExtractionAudit,
)

logger = logging.getLogger(__name__)

# ─── Heading patterns (shared with document_parser) ─────────────────────────

_PREFIX = r"(?:(?:[IVXivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?\s*"

_HEADING_PATTERNS = [
    ("abstract", [r"(?i)^\s*abstract\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("keywords", [r"(?i)^\s*keywords?\b\s*(?:[:\-—\.]\s*)?(.*)", r"(?i)^\s*index\s+terms?\b\s*(?:[:\-—\.]\s*)?(.*)", r"(?i)^\s*key\s*words?\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("introduction", [rf"(?i)^\s*{_PREFIX}introduction\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("literature_review", [rf"(?i)^\s*{_PREFIX}(?:literature\s+review|related\s+works?|previous\s+works?|background|prior\s+works?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("methodology", [rf"(?i)^\s*{_PREFIX}(?:methodology|methods?|materials\s+and\s+methods|approach|proposed\s+(?:method|approach|system|framework|model))\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("experimental_setup", [rf"(?i)^\s*{_PREFIX}(?:experimental?(?!\s+(?:results?|findings))\s*(?:setup|design|configuration|details?|procedures?|section|methods?|work)?|experiments?|implementation\s+details|implementation|dataset|data\s+collection|data\s+preprocessing)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("results", [
        # Most specific FIRST: "Results and Discussion" must be consumed
        # whole. With the generic pattern first, "Results" matched and
        # "and Discussion" fell out as the remainder -- becoming a stray
        # two-word body paragraph under a heading titled just "Results".
        rf"(?i)^\s*{_PREFIX}results?\s+(?:and|&)\s+(?:discussion|analysis)\b\s*(?:[:\-—\.]\s*)?(.*)",
        rf"(?i)^\s*{_PREFIX}(?:results?|findings|evaluation|performance|analysis\s+(?:and|&)\s+results?)\b\s*(?:[:\-—\.]\s*)?(.*)",
    ]),
    ("discussion", [rf"(?i)^\s*{_PREFIX}(?:discussion|limitations?(?!\s*(?:and|&)\s*future))\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("conclusion", [rf"(?i)^\s*{_PREFIX}(?:conclusions?|summary|concluding\s+remarks?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("future_work", [rf"(?i)^\s*{_PREFIX}(?:future\s+work|future\s+directions?|limitations?\s+(?:and|&)\s+future)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("acknowledgments", [rf"(?i)^\s*{_PREFIX}(?:acknowledge?ments?|funding|financial\s+support|conflicts?\s+of\s+interest|competing\s+interests?|data\s+availability(?:\s+statement)?|author\s+contributions?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("references", [
        rf"(?i)^\s*{_PREFIX}(?:references|bibliography|works\s+cited)\b\s*(?:[:\-—\.]\s*)?(.*)",
        rf"(?i)^\s*{_PREFIX}reference\s*(?:[:\-—\.]\s*)?()$",
    ]),
]


def _match_heading(text: str) -> Optional[tuple[str, str]]:
    """Match text against known section heading patterns.
    Returns (section_type, remainder_text) if matched.

    Ported from document_parser.py's (PDF) richer version, which this had
    drifted from: previously every category except abstract/keywords
    required an EXACT match to end-of-string (`\\s*$`), so a heading with
    a trailing colon ("Introduction:") or any text sharing its paragraph
    ("Related Work: This section...") simply failed to match at all in
    DOCX documents, even though the identical heading matched fine via
    the PDF path -- silently merging that whole section's content into
    whichever section came before it. Also added "previous work" (present
    in the PDF list, missing here) and "works cited" as reference-section
    aliases. re.DOTALL matches the PDF version so a heading and its first
    paragraph sharing one merged text block still captures the FULL
    remainder, not just its first line.
    """
    stripped = text.strip()
    for section_type, patterns in _HEADING_PATTERNS:
        for pattern in patterns:
            match = re.search(pattern, stripped, re.DOTALL)
            if match:
                return section_type, match.group(1).strip()
    return None


_NUMBERED_HEADING_RE = re.compile(r'^\d+(?:\.\d+)*\.?\s+\S')
_CAPTION_LIKE_RE = re.compile(r'(?i)^(?:fig(?:ure)?|table|scheme|chart|plate|eq(?:uation)?)\.?\s*[IVX\d]+\b')


def _looks_like_structural_heading(text: str, is_bold: bool) -> bool:
    """Recognize a section heading by its FORM rather than by its NAME.

    The name-based patterns above only know ~11 semantic headings
    (introduction, methodology, results, ...). Real manuscripts are full
    of domain-specific headings -- "4.1. XRD", "5.1. Catalyst test",
    "Characterization Techniques", "Synthesis of NiO NPs using Hyacinth
    Bean Seed Powder" -- which match none of them. Without a structural
    check those headings are invisible, so every paragraph under them
    keeps accumulating into whichever section came BEFORE, which is how a
    one-line "Keywords" section ends up holding 15,000+ characters of
    introduction, methods and results (observed directly on a real
    manuscript).

    Deliberately conservative: a heading is short, is not a caption or a
    reference entry, does not read as a sentence, and carries at least one
    positive signal (bold, a "2.1."-style number, or a trailing colon).

    This intentionally does NOT reuse
    heading_hierarchy.looks_like_generic_heading (the PDF path's
    equivalent): that one rejects any line ending in ':' because in a
    noisy PDF block stream a trailing colon usually marks a label inside
    running prose. A DOCX gives us real paragraph boundaries and an
    explicit bold flag instead, where a standalone bold "Effect of pH:" /
    "Antibacterial test:" paragraph is a perfectly ordinary heading -- so
    applying the PDF rule here would drop several real sections. Keep the
    two in sync in spirit (both exist to stop un-named headings from
    silently merging into the previous section); only the colon and
    font-size rules should differ, for the reason above.
    """
    t = text.strip()
    if not t or len(t) > 120:
        return False
    # Captions and reference entries are handled by their own detectors and
    # must never be promoted to headings.
    if _CAPTION_LIKE_RE.match(t) or t.startswith('['):
        return False
    # An email/corresponding-author line is bold in many templates but is
    # author metadata, not a heading.
    if '@' in t:
        return False

    numbered = bool(_NUMBERED_HEADING_RE.match(t))
    # Sentence-final punctuation means prose, not a heading. A trailing
    # colon is the opposite -- an explicit heading signal ("Experimental
    # details:") -- so it is not treated as sentence-final here.
    if t.endswith(('.', '!', '?')) and not numbered:
        return False
    # A heading is a label, not a paragraph: reject anything with several
    # sentences in it even if it squeaked under the length cap. The
    # numbering prefix is stripped first -- "2.1.  Antibacterial activity
    # studies" otherwise reads as a sentence boundary to this check
    # (period, spaces, capital letter) and every numbered subsection in
    # the document would be rejected as prose.
    body = re.sub(r'^\d+(?:\.\d+)*\.?\s*', '', t)
    if len(re.findall(r'[.!?]\s+[A-Z]', body)) >= 1:
        return False

    return bool(is_bold or numbered or t.endswith(':'))


def _heading_level_from_numbering(text: str) -> int:
    """Depth implied by a "4.1.2"-style prefix (4 -> 1, 4.1 -> 2, ...)."""
    m = re.match(r'^(\d+(?:\.\d+)*)', text.strip())
    if not m:
        return 1
    return min(len(m.group(1).split('.')), 4)


def _author_text_without_superscripts(paragraph, fallback: str) -> str:
    """Rebuild an author/affiliation line with its superscript affiliation
    markers turned back into separators.

    python-docx flattens runs, so a byline typeset as
    "Sumantha H. S{sup:a}Ambika A. V{sup:b}, Suresha B. L{sup:a *}, Navya
    N{sup:a}" arrives as the single run-together string
    "Sumantha H. S aAmbika A. V b, Suresha B. La *,  Navya Na" -- the
    marker glues one author's surname onto the next author's given name
    ("S aAmbika"), which is both unreadable in the rendered PDF and
    unparseable by every downstream author splitter. The superscript flag
    is the one reliable signal for which characters were markers, so drop
    those runs and leave a comma in their place.
    """
    try:
        runs = list(paragraph.runs)
    except Exception:
        return fallback
    if not runs:
        return fallback

    parts = []
    for run in runs:
        if run.font is not None and run.font.superscript:
            parts.append(", ")
        else:
            parts.append(run.text)
    rebuilt = "".join(parts)

    # Normalize what the substitution leaves behind. Order matters: the
    # "*" corresponding-author mark is dropped BEFORE collapsing repeated
    # separators, otherwise removing it re-introduces the ", ," it was
    # sitting between.
    rebuilt = re.sub(r'\s+', ' ', rebuilt)
    rebuilt = rebuilt.replace('*', ' ')
    rebuilt = re.sub(r'(?:\s*,\s*)+', ', ', rebuilt)
    rebuilt = rebuilt.strip().strip(',').strip()
    return rebuilt or fallback


def _is_author_line(text: str) -> bool:
    """Check if text looks like author metadata (email, affiliation, ORCID)."""
    return bool(re.search(
        r"@|\bdept\.?\b|department|university|institute|college|email|orcid|\d{4}-\d{4}",
        text, re.IGNORECASE
    ))


_NAME_LINE_RE = re.compile(r"^[A-Z][\w.'\-]*(?:\s+[A-Z][\w.'\-]*)*(?:\s*[,;&]\s*[A-Z][\w.'\-]*(?:\s+[A-Z][\w.'\-]*)*)*$")


def _looks_like_author_names(text: str) -> bool:
    """Conservative, capitalized-tokens-only check for a line that reads
    like one or more author names, used only as the last-resort signal in
    the author zone -- after the stronger email/orcid/department check in
    _is_author_line. This replaces a bare `len(text) < 100` fallback,
    which swept ANY short paragraph right after the title into the author
    list -- a subtitle, or a short opening sentence of an abstract with no
    explicit "Abstract" heading immediately before it, both matched just
    as easily as a real author-name line did. Author-name lines are made
    of capitalized words/initials, separated by commas/semicolons/
    ampersands for multiple authors, and essentially never end in
    sentence-ending punctuation -- unlike ordinary prose, which almost
    always does and commonly mixes in lowercase connective words.
    """
    stripped = text.strip()
    if not stripped or len(stripped) >= 100:
        return False
    if stripped[-1] in '.!?':
        return False
    return bool(_NAME_LINE_RE.match(stripped))


def _is_figure_caption(text: str) -> bool:
    return bool(re.search(r'(?i)^(?:fig(?:ure)?\.?\s*\d+)', text.strip()))


def _is_table_caption(text: str) -> bool:
    return bool(re.search(r'(?i)^(?:table\s+[IVX\d]+)', text.strip()))


def _is_equation_text(text: str) -> bool:
    """Detect if a text block is a display equation.

    This used to check only `has_number and has_math`, where `has_math`
    treated a bare ASCII hyphen as a math character -- meaning any prose
    paragraph containing a hyphenated word ("state-of-the-art", "GIS-based",
    "agent-based" -- extremely common in academic writing) and ending in a
    parenthetical number (a citation, a page reference, anything) was
    misclassified as an equation. Once classified that way, equation_agent.py
    wraps the ENTIRE paragraph in LaTeX math mode ($\\displaystyle ... $),
    which doesn't respect prose word-spacing the way text mode does --
    rendering what should be readable prose as a visually run-together
    block. Ported the same word-count/sentence-count rejection and
    hyphen-excluding math-character set already proven for the PDF parsing
    path in document_parser.py's _is_equation_block, rather than duplicating
    a second, independently-drifting heuristic.
    """
    from app.services.document_parser import _is_equation_block
    return _is_equation_block(text)


def _extract_images_from_docx(docx_path: str) -> dict[str, bytes]:
    """Extract all images from the DOCX zip structure.
    
    Returns a dict of {relative_path_in_docx: image_bytes}.
    """
    images = {}
    try:
        with zipfile.ZipFile(docx_path, 'r') as z:
            for name in z.namelist():
                if name.startswith('word/media/'):
                    ext = Path(name).suffix.lower()
                    if ext in ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.svg', '.emf', '.wmf'):
                        images[name] = z.read(name)
    except Exception as e:
        logger.error(f"Failed to extract images from DOCX: {e}")
    return images


def _has_math_content(paragraph) -> bool:
    """Check if a python-docx paragraph contains Office Math (OMML) elements."""
    from lxml import etree
    MATH_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
    for child in paragraph._element:
        if child.tag.startswith(MATH_NS):
            return True
    return False


def _extract_math_text(paragraph) -> str:
    """Extract text content from Office Math elements in a paragraph."""
    from lxml import etree
    MATH_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
    math_texts = []
    for child in paragraph._element.iter():
        if child.tag == f'{MATH_NS}t':
            if child.text:
                math_texts.append(child.text)
    return ''.join(math_texts)


class DocxParser:
    """Structural parser for DOC/DOCX files."""

    def parse(self, docx_path: str) -> DocumentIR:
        """Parse a DOCX file into a DocumentIR."""
        try:
            import docx as python_docx
        except ImportError:
            logger.error("python-docx not installed")
            return DocumentIR(source_filename=os.path.basename(docx_path), source_type="docx")

        doc = python_docx.Document(docx_path)
        filename = os.path.basename(docx_path)

        ir = DocumentIR(
            source_filename=filename,
            source_type="docx",
            total_pages=1,  # DOCX doesn't have page numbers
        )

        # ─── Step 1: Extract images from the zip ───
        raw_images = _extract_images_from_docx(docx_path)
        image_list = list(raw_images.items())

        # ─── Step 2: Parse document structure ───
        order_counter = 0
        paragraph_counter = 0
        section_counter = 0
        figure_counter = 0
        table_counter = 0
        equation_counter = 0
        reference_counter = 0
        list_counter = 0

        title_found = False
        in_author_zone = False
        in_references = False
        current_section_id: Optional[str] = None
        current_list_items: list[str] = []
        current_list_type: str = "bullet"

        def _flush_list():
            nonlocal list_counter, order_counter, current_list_items, current_list_type
            if current_list_items:
                list_counter += 1
                list_id = f"list_{list_counter:03d}"
                ir.lists.append(ListElement(
                    id=list_id,
                    order=order_counter,
                    items=current_list_items[:],
                    list_type=current_list_type,
                ))
                order_counter += 1
                if current_section_id:
                    for sec in ir.sections:
                        if sec.id == current_section_id:
                            sec.content_ids.append(list_id)
                            break
                current_list_items = []

        # Process paragraphs
        for para in doc.paragraphs:
            text = para.text.strip()
            style_name = (para.style.name or "").lower() if para.style else ""

            if not text:
                _flush_list()
                continue

            # ── Heading candidacy is decided BEFORE list capture ──
            # Word applies its "List Paragraph" style to any paragraph that
            # was ever part of a list, and manuscript authors routinely
            # leave real headings carrying it. Because the list check below
            # matches on `"list" in style_name` and then `continue`s
            # unconditionally, EVERY such heading used to be swallowed as a
            # list item before heading detection ever ran -- observed
            # directly on a real manuscript where "Introduction",
            # "Results and Discussion" and six more headings all vanished
            # this way, collapsing the whole paper into four sections.
            # A numbered heading ("2. Experimental") was lost the same way
            # via the `^\d+[.)]\s` numbered-list pattern.
            first_run_bold = bool(para.runs and para.runs[0].bold)
            _heading_match_pre = _match_heading(text)
            _is_heading_style = "heading" in style_name
            _is_structural_heading = _looks_like_structural_heading(text, first_run_bold)
            _heading_candidate = bool(_heading_match_pre or _is_heading_style or _is_structural_heading)

            # ── Check for list items ──
            is_list_item = "list" in style_name or text.startswith(("•", "-", "–", "—"))
            is_numbered = bool(re.match(r'^\d+[.)]\s', text)) or "list number" in style_name

            if (is_list_item or is_numbered) and not _heading_candidate:
                current_list_type = "numbered" if is_numbered else "bullet"
                # Clean the marker
                cleaned = re.sub(r'^[\d.)\-•–—\s]+', '', text).strip()
                current_list_items.append(cleaned if cleaned else text)
                continue
            else:
                _flush_list()

            # ── Title detection ──
            if not title_found:
                if "title" in style_name or (
                    para.runs and para.runs[0].bold and len(text) < 200
                ):
                    ir.title = text
                    title_found = True
                    in_author_zone = True
                    order_counter += 1
                    continue
                # First substantial text as title fallback
                if len(text) > 5 and len(text) < 200:
                    ir.title = text
                    title_found = True
                    in_author_zone = True
                    order_counter += 1
                    continue

            # ── Heading detection (section or subsection) ──
            is_heading = _is_heading_style
            heading_level = 1
            if is_heading:
                # Extract level from style name (e.g., "Heading 2" → level 2)
                level_match = re.search(r'(\d+)', style_name)
                if level_match:
                    heading_level = int(level_match.group(1))
            elif _is_structural_heading:
                # No style to read a level from -- take it from the
                # heading's own numbering ("4.1. XRD" -> level 2).
                heading_level = _heading_level_from_numbering(text)

            heading_match = _heading_match_pre
            section_type = heading_match[0] if heading_match else None
            remainder = heading_match[1] if heading_match else ""

            if is_heading or section_type or _is_structural_heading:
                _flush_list()
                in_author_zone = False
                section_counter += 1
                sec_id = f"section_{section_counter:03d}"
                current_section_id = sec_id

                if section_type == "references":
                    in_references = True
                    
                header_text = text
                if remainder and remainder in text:
                    header_text = text.replace(remainder, "").strip(" -:—.")

                sec = SectionElement(
                    id=sec_id,
                    heading=header_text if header_text else text,
                    section_type=section_type or "other",
                    level=heading_level,
                    order=order_counter,
                )
                ir.sections.append(sec)
                order_counter += 1
                
                if remainder:
                    paragraph_counter += 1
                    para = ParagraphElement(
                        id=f"para_{paragraph_counter:03d}",
                        content=remainder,
                        order=order_counter,
                        section_id=current_section_id,
                    )
                    ir.paragraphs.append(para)
                    sec.content_ids.append(para.id)
                    order_counter += 1
                    
                continue

            # ── Author zone ──
            # Everything between the title and the first real section
            # heading IS the author block in a manuscript, so the zone is
            # trusted by POSITION and closed by the heading branch above
            # rather than by a per-line name test. The previous per-line
            # test closed the zone permanently on its first miss, and the
            # strict capitalized-tokens name regex it used cannot match a
            # real byline carrying superscript affiliation markers --
            # "Sumantha H. S aAmbika A. V b, Suresha B. La *,  Navya Na"
            # fails on the merged "aAmbika" and the "*", which closed the
            # zone before the affiliation lines that follow were ever
            # examined, leaving the document with zero authors.
            # Long prose still closes the zone, so a paper whose abstract
            # has no heading doesn't get its opening paragraph eaten.
            if in_author_zone:
                looks_like_prose = len(text) > 300 and not _is_author_line(text)
                # A paragraph carrying no letters/digits at all (a stray
                # zero-width-space or formatting-only line, common right
                # under a title) is not an author -- it would otherwise be
                # stored as an empty-looking author element.
                has_real_content = bool(re.search(r'[A-Za-z0-9]', text))
                if looks_like_prose or not has_real_content:
                    if looks_like_prose:
                        in_author_zone = False
                else:
                    subtype = "name"
                    if re.search(r'@\S+\.\S+', text):
                        subtype = "email"
                    elif re.search(r'orcid|0000-\d{4}', text, re.IGNORECASE):
                        subtype = "orcid"
                    elif re.search(r'\bdept\.?\b|department|university|institute|college|school of', text, re.IGNORECASE):
                        subtype = "affiliation"

                    text = _author_text_without_superscripts(para, text)

                    ir.authors.append(AuthorElement(
                        id=f"author_{len(ir.authors)+1:03d}",
                        content=text,
                        subtype=subtype,
                        order=order_counter,
                    ))
                    order_counter += 1
                    continue

            # ── Figure caption ──
            if _is_figure_caption(text):
                ir.captions.append(CaptionElement(
                    id=f"caption_{len(ir.captions)+1:03d}",
                    content=text,
                    caption_type="figure",
                    order=order_counter,
                ))
                order_counter += 1
                continue

            # ── Table caption ──
            if _is_table_caption(text):
                ir.captions.append(CaptionElement(
                    id=f"caption_{len(ir.captions)+1:03d}",
                    content=text,
                    caption_type="table",
                    order=order_counter,
                ))
                order_counter += 1
                continue

            # ── Equation detection ──
            has_math = _has_math_content(para)
            if has_math or _is_equation_text(text):
                equation_counter += 1
                math_text = _extract_math_text(para) if has_math else text
                eq_num_match = re.search(r'\((\d+[a-z]?)\)$', text)
                ir.equations.append(EquationElement(
                    id=f"equation_{equation_counter:03d}",
                    latex=math_text or text,
                    equation_number=eq_num_match.group(1) if eq_num_match else None,
                    order=order_counter,
                ))
                order_counter += 1
                continue

            # ── Reference entry ──
            if in_references:
                reference_counter += 1
                ref_num_match = re.match(r'^\[(\d+)\]', text)
                ir.references.append(ReferenceElement(
                    id=f"reference_{reference_counter:03d}",
                    raw_text=text,
                    ref_number=ref_num_match.group(1) if ref_num_match else str(reference_counter),
                    order=order_counter,
                ))
                order_counter += 1
                continue

            # ── Regular paragraph ──
            paragraph_counter += 1
            has_bold = any(run.bold for run in para.runs if run.bold is not None)
            has_italic = any(run.italic for run in para.runs if run.italic is not None)

            para_id = f"paragraph_{paragraph_counter:03d}"
            ir.paragraphs.append(ParagraphElement(
                id=para_id,
                content=text,
                section_id=current_section_id,
                has_bold=has_bold,
                has_italic=has_italic,
                order=order_counter,
            ))
            # Link to current section
            if current_section_id:
                for sec in ir.sections:
                    if sec.id == current_section_id:
                        sec.content_ids.append(para_id)
                        break
            order_counter += 1

        _flush_list()

        # ─── Step 3: Parse tables ───
        for tbl in doc.tables:
            table_counter += 1
            table_id = f"table_{table_counter:03d}"

            rows_data = []
            for row in tbl.rows:
                row_cells = []
                for cell in row.cells:
                    row_cells.append(cell.text.strip())
                rows_data.append(row_cells)

            if not rows_data:
                continue

            headers = rows_data[0] if rows_data else []
            body_rows = rows_data[1:] if len(rows_data) > 1 else []

            # Find matching caption
            caption_text = ""
            for cap in ir.captions:
                if cap.caption_type == "table" and not cap.linked_element_id:
                    caption_text = cap.content
                    cap.linked_element_id = table_id
                    break

            ir.tables.append(TableElement(
                id=table_id,
                caption=caption_text,
                headers=headers,
                rows=body_rows,
                num_columns=len(headers),
                num_rows=len(body_rows),
                order=order_counter,
            ))
            order_counter += 1

        # ─── Step 4: Create figure elements from extracted images ───
        for img_path, img_bytes in image_list:
            figure_counter += 1
            fig_id = f"figure_{figure_counter:03d}"
            ext = Path(img_path).suffix.lstrip('.').lower()
            if ext == 'jpeg':
                ext = 'jpg'

            # Find matching caption
            caption_text = ""
            for cap in ir.captions:
                if cap.caption_type == "figure" and not cap.linked_element_id:
                    caption_text = cap.content
                    cap.linked_element_id = fig_id
                    break

            from PIL import Image as PILImage
            try:
                img = PILImage.open(io.BytesIO(img_bytes))
                w, h = img.size
            except Exception:
                w, h = 0, 0

            # Skip tiny images (likely icons/bullets)
            if w < 50 or h < 50:
                figure_counter -= 1
                continue

            ir.figures.append(FigureElement(
                id=fig_id,
                caption=caption_text or f"Figure {figure_counter}",
                image_width=w,
                image_height=h,
                image_ext=ext,
                image_bytes=img_bytes,
                order=order_counter,
            ))
            order_counter += 1

        # ─── Step 5: Build raw text fallback ───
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
            total_pages=1,
            extracted_pages=1,
            total_paragraphs=paragraph_counter,
            total_figures=len(image_list),
            extracted_figures=len(ir.figures),
            total_tables=len(doc.tables),
            extracted_tables=len(ir.tables),
            total_equations=equation_counter,
            extracted_equations=len(ir.equations),
            total_authors=len(ir.authors),
            extracted_authors=len(ir.authors),
            total_references=reference_counter,
            extracted_references=len(ir.references),
            total_sections=section_counter,
        )

        if ir.audit.extracted_figures < ir.audit.total_figures:
            ir.audit.add_warning(
                f"Missing {ir.audit.total_figures - ir.audit.extracted_figures} figures"
            )

        logger.info(
            f"DOCX Parsed: {len(ir.sections)} sections, {len(ir.paragraphs)} paragraphs, "
            f"{len(ir.tables)} tables, {len(ir.figures)} figures, "
            f"{len(ir.equations)} equations, {len(ir.references)} references"
        )

        return ir


docx_parser = DocxParser()
