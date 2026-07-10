"""Intelligent Document Parser using PyMuPDF.

Implements the IEEE Reconstruction Pipeline:
  Step 1 — Extract every element independently with spatial metadata (type, page, bbox, font)
  Step 2 — Build reading order using page → Y → X (with two-column detection)
  Step 3 — Build relationships (figure↔caption, table↔caption, author↔affiliation)
"""

import logging
import re
from pathlib import Path

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)

# ─── Element type constants ───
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

# ─── Section heading patterns (reused from section_classifier) ───
_PREFIX = r"(?:(?:[IVXivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?\s*"

_HEADING_PATTERNS = [
    ("abstract", [r"(?i)^\s*abstract\s*$", r"(?i)^\s*abstract\s*[:\-—]"]),
    ("keywords", [r"(?i)^\s*keywords?\s*[:\-—]", r"(?i)^\s*index\s+terms?\s*[:\-—]", r"(?i)^\s*key\s*words?\s*$"]),
    ("introduction", [rf"(?i)^\s*{_PREFIX}(?:introduction)\s*$"]),
    ("literature_review", [rf"(?i)^\s*{_PREFIX}(?:literature\s+review|related\s+work|background|prior\s+work)\s*$"]),
    ("methodology", [rf"(?i)^\s*{_PREFIX}(?:methodology|methods?|approach|proposed\s+(?:method|approach|system|framework|model))\s*$"]),
    ("experimental_setup", [rf"(?i)^\s*{_PREFIX}(?:experimental?\s*(?:setup|design|configuration)|experiments?|implementation|dataset)\s*$"]),
    ("results", [
        rf"(?i)^\s*{_PREFIX}(?:results?|findings|evaluation|performance|analysis\s+(?:and|&)\s+results?)\s*$",
        rf"(?i)^\s*{_PREFIX}results?\s+(?:and|&)\s+(?:discussion|analysis)\s*$",
    ]),
    ("discussion", [rf"(?i)^\s*{_PREFIX}discussion\s*$"]),
    ("conclusion", [rf"(?i)^\s*{_PREFIX}(?:conclusions?|summary|concluding\s+remarks?)\s*$"]),
    ("future_work", [rf"(?i)^\s*{_PREFIX}(?:future\s+work|future\s+directions?|limitations?\s+(?:and|&)\s+future)\s*$"]),
    ("acknowledgments", [rf"(?i)^\s*{_PREFIX}(?:acknowledgm?ents?)\s*$"]),
    ("references", [rf"(?i)^\s*{_PREFIX}(?:references|bibliography)\s*$"]),
]


def _match_heading(text: str) -> str | None:
    """Match text against known section heading patterns. Returns section type or None."""
    stripped = text.strip()
    for section_type, patterns in _HEADING_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, stripped):
                return section_type

    # Spaceless fallback (e.g. "I N T R O D U C T I O N")
    spaceless = re.sub(r'\s+', '', stripped).lower()
    sp_prefix = r"^(?:(?:[ivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?"
    sp_map = {
        "abstract": [r"^abstract$"],
        "keywords": [r"^keywords?:?", r"^indexterms?:?"],
        "introduction": [rf"{sp_prefix}introduction$"],
        "literature_review": [rf"{sp_prefix}(?:literaturereview|relatedwork|background|priorwork)$"],
        "methodology": [rf"{sp_prefix}(?:methodology|methods?|approach|proposed(?:method|approach|system|framework|model))$"],
        "experimental_setup": [rf"{sp_prefix}(?:experimental(?:setup|design|configuration)|experiments?|implementation|dataset)$"],
        "results": [rf"{sp_prefix}(?:results?|findings|evaluation|performance|analysis(?:and|&)results?)$"],
        "discussion": [rf"{sp_prefix}discussion$"],
        "conclusion": [rf"{sp_prefix}(?:conclusions?|summary|concludingremarks?)$"],
        "future_work": [rf"{sp_prefix}(?:futurework|futuredirections?|limitations?(?:and|&)future)$"],
        "acknowledgments": [rf"{sp_prefix}acknowledgm?ents?$"],
        "references": [rf"{sp_prefix}(?:references|bibliography)$"],
    }
    for section_type, patterns in sp_map.items():
        for pattern in patterns:
            if re.search(pattern, spaceless):
                return section_type
    return None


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


def _block_text(block: dict) -> str:
    """Extract text from a PyMuPDF block dict, joining lines."""
    text_parts = []
    for line in block.get("lines", []):
        line_text = ""
        for span in line.get("spans", []):
            line_text += span.get("text", "") + " "
        text_parts.append(line_text.strip())
    return "\n".join(text_parts).strip()


def _is_author_content(text: str) -> bool:
    """Check if text looks like author metadata (names, emails, affiliations)."""
    return bool(re.search(
        r"@|department|university|institute|college|email|orcid|author|\d{4}-\d{4}",
        text, re.IGNORECASE
    ))


def _is_figure_caption(text: str) -> bool:
    return bool(re.search(r'(?i)^(?:fig(?:ure)?\.?\s*\d+)', text.strip()))


def _is_table_caption(text: str) -> bool:
    return bool(re.search(r'(?i)^(?:table\s+[IVX\d]+)', text.strip()))


def _is_equation_block(text: str) -> bool:
    """Detect if a text block is a display equation."""
    stripped = text.strip()
    # Has equation number at end: (1), [1]
    has_number = bool(re.search(r'\(\d+\)$|\[\d+\]$', stripped))
    # Has math symbols
    has_math = bool(re.search(r'[=+\-*/∑∏∫∞<>]', stripped))
    # Has LaTeX math commands
    has_commands = bool(re.search(r'\\[a-zA-Z]+', stripped))
    # High density of non-alphanumeric
    math_density = sum(not c.isalnum() and not c.isspace() for c in stripped) / max(len(stripped), 1)

    if has_number and has_math:
        return True
    if has_commands and math_density > 0.15 and stripped.count('\n') < 4:
        return True
    return False


def _detect_two_column(elements: list[dict], page_width: float) -> bool:
    """Detect if the page uses a two-column layout by analyzing x-coordinate distribution."""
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
    # If both sides have significant blocks, it's two-column
    return left_count > 3 and right_count > 3


def _reading_order_key(element: dict, page_width: float, is_two_col: bool):
    """Generate a sort key for reading order: page → column → y → x."""
    page = element.get("page", 0)
    bbox = element.get("bbox", [0, 0, 0, 0])
    x0, y0 = bbox[0], bbox[1]

    if is_two_col:
        midpoint = page_width / 2
        center_x = (bbox[0] + bbox[2]) / 2
        # Column 0 = left, Column 1 = right
        # Wide elements (spanning both columns) get column -1 so they sort first at their y position
        width = bbox[2] - bbox[0]
        if width > page_width * 0.6:
            col = -1  # Full-width element
        elif center_x < midpoint:
            col = 0
        else:
            col = 1
        return (page, col, y0, x0)
    else:
        return (page, 0, y0, x0)


def _geometric_distance(bbox1: list, bbox2: list) -> float:
    """Calculate vertical distance between two bboxes (center to center)."""
    if not bbox1 or not bbox2:
        return float('inf')
    cy1 = (bbox1[1] + bbox1[3]) / 2
    cy2 = (bbox2[1] + bbox2[3]) / 2
    return abs(cy1 - cy2)


class DocumentParser:
    """Extracts structured layout and elements from academic documents."""

    def __init__(self):
        pass

    def parse_pdf(self, pdf_path: str) -> dict:
        """Parse a PDF into spatially-aware elements with reading order.

        Returns:
            {
                "elements": [...],  # All elements sorted in reading order
                "tables": [...],    # Structured table data
                "figures": [...],   # Figure image data
                "equations": [...], # Equation blocks
                "raw_text": str,    # Flat text for backwards compatibility
                "page_widths": [...],
            }
        """
        doc = fitz.open(pdf_path)

        elements = []       # All spatially-tagged elements
        raw_tables = []      # Structured table data (headers + rows)
        raw_figures = []     # Figure image data
        raw_equations = []   # Equation blocks
        page_widths = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            page_width = page.rect.width
            page_widths.append(page_width)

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
                        # Heuristic: filter false-positive tables
                        rows_with_multi_cols = sum(
                            1 for row in cleaned_rows
                            if sum(1 for c in row if c and c.strip()) > 1
                        )
                        if rows_with_multi_cols == 0 or (rows_with_multi_cols / len(cleaned_rows) < 0.25):
                            continue

                        # Check header word count
                        header_populated = [c for c in cleaned_rows[0] if c.strip()]
                        if header_populated:
                            avg_words = sum(len(c.split()) for c in header_populated) / len(header_populated)
                            if avg_words > 8:
                                continue

                        # Overall word density check
                        total_cells = sum(1 for row in cleaned_rows for c in row if c and c.strip())
                        total_words = sum(len(c.split()) for row in cleaned_rows for c in row if c and c.strip())
                        if total_cells > 0 and (total_words / total_cells) > 20:
                            continue

                        table_id = f"table_p{page_num+1}_{i+1}"
                        table_entry = {
                            "id": table_id,
                            "headers": cleaned_rows[0],
                            "rows": cleaned_rows[1:],
                            "page": page_num + 1,
                            "bbox": list(tab.bbox),
                        }
                        raw_tables.append(table_entry)

                        # Also add as an element for reading-order placement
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

                    # Get image position on page
                    img_bbox = [0, 0, width, height]
                    try:
                        rects = page.get_image_rects(xref)
                        if rects:
                            r = rects[0]
                            img_bbox = [r.x0, r.y0, r.x1, r.y1]
                    except Exception:
                        pass

                    fig_id = f"fig_p{page_num+1}_{img_index+1}"
                    fig_entry = {
                        "id": fig_id,
                        "xref": xref,
                        "page": page_num + 1,
                        "bbox": img_bbox,
                        "y0": img_bbox[1],
                        "width": width,
                        "height": height,
                        "ext": image_ext,
                        "bytes": image_bytes,
                        "caption": None,  # Will be assigned by proximity in Step 3
                    }
                    raw_figures.append(fig_entry)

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
                if block.get("type") != 0:  # text blocks only
                    continue

                text = _block_text(block)
                if not text:
                    continue

                font_size, is_bold = _block_font_info(block)
                bbox = list(block.get("bbox", [0, 0, 0, 0]))

                elements.append({
                    "type": PARAGRAPH,  # Will be reclassified below
                    "page": page_num + 1,
                    "bbox": bbox,
                    "text": text,
                    "font_size": font_size,
                    "is_bold": is_bold,
                })

        doc.close()

        # ─── Step 1d: Classify element types based on content + font ───
        # Find the largest font size on page 1 (likely the title)
        page1_elements = [e for e in elements if e["page"] == 1 and e.get("text")]
        font_sizes_p1 = [e.get("font_size", 10) for e in page1_elements]
        max_font_p1 = max(font_sizes_p1) if font_sizes_p1 else 14

        title_found = False
        in_author_zone = False
        first_heading_found = False

        for el in elements:
            if el["type"] != PARAGRAPH:
                continue  # Skip already-typed elements (TABLE, FIGURE)

            text = el["text"]
            font_size = el.get("font_size", 10)
            page = el["page"]

            # ── Title detection: largest font on page 1, before any heading ──
            if page == 1 and not title_found and not first_heading_found:
                if font_size >= max_font_p1 - 1 and len(text) < 300:
                    el["type"] = TITLE
                    title_found = True
                    in_author_zone = True
                    continue

            # ── Author zone: between title and first section heading on page 1 ──
            if in_author_zone and page == 1:
                heading = _match_heading(text)
                if heading:
                    in_author_zone = False
                    first_heading_found = True
                    el["type"] = SECTION
                    el["section_type"] = heading
                    continue

                # Classify author-zone content
                if re.search(r'@\S+\.\S+', text) and len(text) < 80:
                    el["type"] = EMAIL
                elif re.search(r'orcid|0000-\d{4}', text, re.IGNORECASE):
                    el["type"] = ORCID
                elif re.search(r'department|university|institute|college|school of', text, re.IGNORECASE):
                    el["type"] = AFFILIATION
                elif len(text) < 100 and not re.search(r'[.;:!?]{2,}', text):
                    el["type"] = AUTHOR
                else:
                    el["type"] = AUTHOR  # Default in author zone
                continue

            # ── Section heading detection ──
            heading = _match_heading(text)
            if heading:
                el["type"] = SECTION
                el["section_type"] = heading
                first_heading_found = True
                continue

            # ── Figure/Table caption detection ──
            if _is_figure_caption(text):
                el["type"] = FIGURE_CAPTION
                continue
            if _is_table_caption(text):
                el["type"] = TABLE_CAPTION
                continue

            # ── Equation detection ──
            if _is_equation_block(text):
                el["type"] = EQUATION
                eq_id = f"eq_{len(raw_equations)+1}"
                raw_equations.append({
                    "id": eq_id,
                    "latex": text,
                    "page": page,
                    "bbox": el["bbox"],
                })
                el["ref_id"] = eq_id
                continue

            # ── Default: paragraph ──
            el["type"] = PARAGRAPH

        # ─── Step 2: Build reading order ───
        # Determine if two-column layout (use page 2+ to avoid title page skew)
        body_elements = [e for e in elements if e["page"] > 1]
        if not body_elements:
            body_elements = elements
        avg_page_width = sum(page_widths) / len(page_widths) if page_widths else 612
        is_two_col = _detect_two_column(body_elements, avg_page_width)

        elements.sort(key=lambda e: _reading_order_key(e, avg_page_width, is_two_col))

        # ─── Step 3: Build relationships ───
        # 3a: Figure ↔ Figure Caption (geometric proximity)
        figure_captions = [e for e in elements if e["type"] == FIGURE_CAPTION]
        for fig in raw_figures:
            best_caption = None
            best_dist = float('inf')
            for cap in figure_captions:
                if cap["page"] != fig["page"]:
                    continue
                dist = _geometric_distance(fig["bbox"], cap["bbox"])
                if dist < best_dist:
                    best_dist = dist
                    best_caption = cap
            if best_caption:
                fig["caption"] = best_caption["text"]
                # Mark caption as consumed so it won't appear in body text
                best_caption["_consumed"] = True
            else:
                fig["caption"] = f"Figure from page {fig['page']}"

        # 3b: Table ↔ Table Caption (prefer caption ABOVE table)
        table_captions = [e for e in elements if e["type"] == TABLE_CAPTION]
        for tbl in raw_tables:
            best_caption = None
            best_dist = float('inf')
            for cap in table_captions:
                if cap["page"] != tbl["page"]:
                    continue
                # Prefer caption above: table.y0 - caption.y1 should be small and positive
                cap_bottom = cap["bbox"][3]
                tbl_top = tbl["bbox"][1]
                dist = abs(tbl_top - cap_bottom)
                if dist < best_dist:
                    best_dist = dist
                    best_caption = cap
            if best_caption:
                tbl["caption"] = best_caption["text"]
                best_caption["_consumed"] = True
            # If no caption found, keep the default (table_agent adds one)

        # 3c: Remove consumed caption elements from body flow
        elements = [e for e in elements if not e.get("_consumed")]

        # ─── Build raw_text for backwards compatibility ───
        text_elements = [e for e in elements if e.get("text")]
        raw_text = "\n\n".join(e["text"] for e in text_elements)

        logger.info(
            f"Parsed PDF: {len(raw_tables)} tables, {len(raw_figures)} figures, "
            f"{len(raw_equations)} equations, {len(elements)} total elements, "
            f"two_column={is_two_col}"
        )

        return {
            "elements": elements,
            "tables": raw_tables,
            "figures": raw_figures,
            "equations": raw_equations,
            "raw_text": raw_text,
            "page_widths": page_widths,
            "is_two_column": is_two_col,
        }


document_parser = DocumentParser()
