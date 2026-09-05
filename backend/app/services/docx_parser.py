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
    ("literature_review", [rf"(?i)^\s*{_PREFIX}(?:literature\s+review|related\s+work|previous\s+work|background|prior\s+work)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("methodology", [rf"(?i)^\s*{_PREFIX}(?:methodology|methods?|materials\s+and\s+methods|approach|proposed\s+(?:method|approach|system|framework|model))\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("experimental_setup", [rf"(?i)^\s*{_PREFIX}(?:experimental?\s*(?:setup|design|configuration)|experiments?|implementation\s+details|implementation|dataset|data\s+collection|data\s+preprocessing)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("results", [
        rf"(?i)^\s*{_PREFIX}(?:results?|findings|evaluation|performance|analysis\s+(?:and|&)\s+results?)\b\s*(?:[:\-—\.]\s*)?(.*)",
        rf"(?i)^\s*{_PREFIX}results?\s+(?:and|&)\s+(?:discussion|analysis)\b\s*(?:[:\-—\.]\s*)?(.*)",
    ]),
    ("discussion", [rf"(?i)^\s*{_PREFIX}(?:discussion|limitations?(?!\s*(?:and|&)\s*future))\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("conclusion", [rf"(?i)^\s*{_PREFIX}(?:conclusions?|summary|concluding\s+remarks?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("future_work", [rf"(?i)^\s*{_PREFIX}(?:future\s+work|future\s+directions?|limitations?\s+(?:and|&)\s+future)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("acknowledgments", [rf"(?i)^\s*{_PREFIX}(?:acknowledgm?ents?|funding|financial\s+support|conflicts?\s+of\s+interest|competing\s+interests?|data\s+availability(?:\s+statement)?|author\s+contributions?)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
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

            # ── Check for list items ──
            is_list_item = "list" in style_name or text.startswith(("•", "-", "–", "—"))
            is_numbered = bool(re.match(r'^\d+[.)]\s', text)) or "list number" in style_name

            if is_list_item or is_numbered:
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
            is_heading = "heading" in style_name
            heading_level = 1
            if is_heading:
                # Extract level from style name (e.g., "Heading 2" → level 2)
                level_match = re.search(r'(\d+)', style_name)
                if level_match:
                    heading_level = int(level_match.group(1))

            heading_match = _match_heading(text)
            section_type = heading_match[0] if heading_match else None
            remainder = heading_match[1] if heading_match else ""

            if is_heading or section_type:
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
            if in_author_zone:
                if _is_author_line(text) or _looks_like_author_names(text):
                    subtype = "name"
                    if re.search(r'@\S+\.\S+', text):
                        subtype = "email"
                    elif re.search(r'orcid|0000-\d{4}', text, re.IGNORECASE):
                        subtype = "orcid"
                    elif re.search(r'\bdept\.?\b|department|university|institute|college|school of', text, re.IGNORECASE):
                        subtype = "affiliation"

                    ir.authors.append(AuthorElement(
                        id=f"author_{len(ir.authors)+1:03d}",
                        content=text,
                        subtype=subtype,
                        order=order_counter,
                    ))
                    order_counter += 1
                    continue
                else:
                    in_author_zone = False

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
