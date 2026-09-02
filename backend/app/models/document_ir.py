"""Canonical Document Intermediate Representation (IR).

This is the single source of truth for the entire extraction → generation pipeline.
Every element extracted from a PDF or DOCX receives a unique ID and positional metadata.
The LLM never discovers content — it only classifies and maps content from this IR.
"""

from __future__ import annotations

import re
from typing import Optional
from pydantic import BaseModel, Field


# ─── Spatial Metadata ───────────────────────────────────────────────────────

class BoundingBox(BaseModel):
    """Bounding box in PDF coordinates (origin = top-left of page)."""
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2


# ─── Base Element ───────────────────────────────────────────────────────────

class IRElement(BaseModel):
    """Base model for every element in the Document IR."""
    id: str                        # Unique ID (e.g., "paragraph_042", "figure_003")
    type: str                      # Element type constant
    page: int = 0                  # 1-indexed page number (0 = unknown / DOCX)
    order: int = 0                 # Global reading order index
    bbox: Optional[BoundingBox] = None  # Spatial position (None for DOCX flow elements)
    font_size: Optional[float] = None
    is_bold: Optional[bool] = None

    # Graph Traversal / Relationships
    reading_order: int = 0         # Position in the logical reading sequence
    previous_element: Optional[str] = None # ID of the preceding element
    next_element: Optional[str] = None     # ID of the succeeding element


# ─── Specific Element Types ─────────────────────────────────────────────────

class AuthorElement(IRElement):
    """An author-zone element: name, affiliation, email, or ORCID."""
    type: str = "author"
    content: str = ""
    subtype: str = "name"         # "name" | "affiliation" | "email" | "orcid" | "corresponding"
    superscripts: list[str] = Field(default_factory=list)


class ParagraphElement(IRElement):
    """A text paragraph with optional formatting metadata."""
    type: str = "paragraph"
    content: str = ""
    section_id: Optional[str] = None   # Linked to the parent SectionElement.id
    has_bold: bool = False
    has_italic: bool = False


class SectionElement(IRElement):
    """A section or subsection heading.

    Structure (level/parent_id/numbering) and semantic classification
    (section_type) are deliberately separate concerns — the source
    document's own heading nesting is never flattened or reshuffled to
    match a canonical outline; category is only ever used for labeling and
    template-section mapping, never for rewriting or discarding structure.
    See app.services.heading_hierarchy.
    """
    type: str = "section"
    heading: str = ""
    section_type: Optional[str] = None  # "abstract" | "introduction" | "methodology" | etc.; None until classified
    level: int = 1                      # 1 = section, 2 = subsection, 3 = subsubsection — from source numbering depth
    parent_id: Optional[str] = None     # nearest enclosing section, by numbering nesting
    numbering: str = ""                 # raw numbering as printed in the source, e.g. "5.7" (for level/parent computation only)
    category_source: str = "original"   # "original" | "inherited" | "llm" | "uncategorized"
    category_confidence: float = 1.0
    content_ids: list[str] = Field(default_factory=list)  # IDs of child elements


class FigureElement(IRElement):
    """An extracted figure/image."""
    type: str = "figure"
    caption: str = ""
    asset_path: Optional[str] = None   # Path where the extracted image is saved
    image_width: int = 0
    image_height: int = 0
    image_ext: str = "png"
    image_bytes: Optional[bytes] = None  # Transient — not serialized to JSON
    surrounding_text: str = ""
    referenced_in_text: list[str] = Field(default_factory=list)

    class Config:
        json_encoders = {bytes: lambda v: f"<{len(v)} bytes>"}


class TableElement(IRElement):
    """An extracted table with structured row/column data."""
    type: str = "table"
    caption: str = ""
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    num_columns: int = 0
    num_rows: int = 0
    has_merged_cells: bool = False
    footnotes: list[str] = Field(default_factory=list)


class EquationElement(IRElement):
    """An extracted equation (display or inline)."""
    type: str = "equation"
    latex: str = ""                    # Best-effort LaTeX reconstruction
    equation_number: Optional[str] = None
    is_inline: bool = False
    is_display: bool = True
    fallback_image_path: Optional[str] = None
    confidence: float = 1.0


class ReferenceElement(IRElement):
    """A single bibliographic reference entry."""
    type: str = "reference"
    raw_text: str = ""
    ref_number: Optional[str] = None
    authors: str = ""
    title: str = ""
    venue: str = ""
    year: str = ""
    doi: Optional[str] = None


class FootnoteElement(IRElement):
    """A footnote or endnote."""
    type: str = "footnote"
    content: str = ""
    marker: str = ""


class ListElement(IRElement):
    """A bulleted or numbered list."""
    type: str = "list"
    items: list[str] = Field(default_factory=list)
    list_type: str = "bullet"


class CaptionElement(IRElement):
    """A standalone caption (figure or table)."""
    type: str = "caption"
    content: str = ""
    caption_type: str = "figure"
    linked_element_id: Optional[str] = None


# ─── Extraction Audit ───────────────────────────────────────────────────────

class ExtractionAudit(BaseModel):
    """Completeness audit comparing source document to extracted IR."""
    total_pages: int = 0
    extracted_pages: int = 0
    total_paragraphs: int = 0
    total_figures: int = 0
    extracted_figures: int = 0
    total_tables: int = 0
    extracted_tables: int = 0
    total_equations: int = 0
    extracted_equations: int = 0
    total_authors: int = 0
    extracted_authors: int = 0
    total_references: int = 0
    extracted_references: int = 0
    total_sections: int = 0
    warnings: list[str] = Field(default_factory=list)
    is_complete: bool = True

    def add_warning(self, msg: str):
        self.warnings.append(msg)
        self.is_complete = False


# ─── Document IR (Root) ────────────────────────────────────────────────────

class DocumentIR(BaseModel):
    """The canonical intermediate representation of a parsed document.

    This structure is the single source of truth between extraction and generation.
    The LLM consumes this IR — it never performs primary extraction.
    """

    # Metadata
    source_filename: str = ""
    source_type: str = ""              # "pdf" | "docx" | "doc" | "txt" | "md"
    total_pages: int = 0
    is_two_column: bool = False

    # Title
    title: str = ""

    # Structured elements
    authors: list[AuthorElement] = Field(default_factory=list)
    sections: list[SectionElement] = Field(default_factory=list)
    paragraphs: list[ParagraphElement] = Field(default_factory=list)
    figures: list[FigureElement] = Field(default_factory=list)
    tables: list[TableElement] = Field(default_factory=list)
    equations: list[EquationElement] = Field(default_factory=list)
    references: list[ReferenceElement] = Field(default_factory=list)
    footnotes: list[FootnoteElement] = Field(default_factory=list)
    lists: list[ListElement] = Field(default_factory=list)
    captions: list[CaptionElement] = Field(default_factory=list)

    # Raw text fallback
    raw_text: str = ""

    # Extraction audit
    audit: ExtractionAudit = Field(default_factory=ExtractionAudit)

    # ── Helpers ──

    def get_element_by_id(self, element_id: str) -> Optional[IRElement]:
        """Find any element by its unique ID."""
        all_elements = (
            self.authors + self.sections + self.paragraphs +
            self.figures + self.tables + self.equations +
            self.references + self.footnotes + self.lists + self.captions
        )
        for el in all_elements:
            if el.id == element_id:
                return el
        return None

    def get_all_elements_sorted(self) -> list[IRElement]:
        """Return all elements sorted by reading order."""
        all_elements: list[IRElement] = (
            self.authors + self.sections + self.paragraphs +
            self.figures + self.tables + self.equations +
            self.references + self.footnotes + self.lists + self.captions
        )
        return sorted(all_elements, key=lambda e: e.order)

    @classmethod
    def from_classified_dict(cls, classified: dict) -> "DocumentIR":
        """Reconstruct a DocumentIR from a classified dict (the format produced
        by to_classified_dict() / section_classifier). This is the inverse
        conversion — used by the reasoning pipeline so it plans and verifies
        against the document's real figures/tables/equations/authors instead
        of an empty stub (an empty IR makes ReasoningVerifier's completeness
        check vacuously pass regardless of what the plan actually covers).
        """
        ir = cls(title=classified.get("title", ""))
        order = 0

        author_elements = classified.get("author_elements") or []
        if author_elements:
            for i, a in enumerate(author_elements):
                ir.authors.append(AuthorElement(
                    id=f"author_{i:03d}",
                    content=a.get("content", ""),
                    subtype=a.get("type", "name"),
                    page=a.get("page") or 0,
                    order=order,
                ))
                order += 1
        else:
            authors_raw = classified.get("authors", "") or ""
            for i, line in enumerate(l for l in authors_raw.split("\n") if l.strip()):
                ir.authors.append(AuthorElement(id=f"author_{i:03d}", content=line.strip(), order=order))
                order += 1

        for s_idx, sec in enumerate(classified.get("sections", [])):
            sec_id = f"section_{s_idx:03d}"
            page_range = sec.get("page_range") or []
            section_el = SectionElement(
                id=sec_id,
                heading=sec.get("heading", ""),
                section_type=sec.get("type", "other"),
                order=order,
                page=page_range[0] if page_range else 0,
            )
            order += 1
            content = sec.get("content", "") or ""
            for p_idx, para_text in enumerate(p for p in re.split(r'\n{2,}', content) if p.strip()):
                para_id = f"{sec_id}_p{p_idx:03d}"
                ir.paragraphs.append(ParagraphElement(
                    id=para_id, content=para_text.strip(), section_id=sec_id, order=order,
                ))
                section_el.content_ids.append(para_id)
                order += 1
            ir.sections.append(section_el)

        def _bbox_from(item: dict) -> Optional[BoundingBox]:
            b = item.get("bbox")
            return BoundingBox(x0=b[0], y0=b[1], x1=b[2], y1=b[3]) if b and len(b) == 4 else None

        for i, tbl in enumerate(classified.get("tables", [])):
            ir.tables.append(TableElement(
                id=tbl.get("id", f"table_{i:03d}"),
                caption=tbl.get("caption", ""),
                headers=tbl.get("headers", []),
                rows=tbl.get("rows", []),
                page=tbl.get("page") or 0,
                bbox=_bbox_from(tbl),
                order=order,
            ))
            order += 1

        for i, fig in enumerate(classified.get("figures", [])):
            ir.figures.append(FigureElement(
                id=fig.get("id", f"figure_{i:03d}"),
                caption=fig.get("caption", ""),
                asset_path=fig.get("storage_path", ""),
                image_width=fig.get("width") or 0,
                image_height=fig.get("height") or 0,
                image_ext=fig.get("ext", "png"),
                page=fig.get("page") or 0,
                bbox=_bbox_from(fig),
                order=order,
            ))
            order += 1

        for i, eq in enumerate(classified.get("equations", [])):
            ir.equations.append(EquationElement(
                id=eq.get("id", f"equation_{i:03d}"),
                latex=eq.get("latex", ""),
                page=eq.get("page") or 0,
                bbox=_bbox_from(eq),
                order=order,
            ))
            order += 1

        return ir

    def to_classified_dict(self) -> dict:
        """Convert to the legacy classified dict format consumed by template_filler.

        This bridges the new IR into the existing pipeline seamlessly.
        """
        # Build authors text
        author_parts = []
        author_elements = []
        for a in self.authors:
            author_elements.append({
                "type": a.subtype,
                "content": a.content,
                "page": a.page,
                "bbox": a.bbox.model_dump() if a.bbox else None,
            })
            author_parts.append(a.content)

        # Build sections list
        sections_list = []
        for sec in self.sections:
            child_texts = []
            page_set = set()
            # (page -> [min_y, max_y]) of this section's content on that page —
            # lets template_filler place media on the correct side of a section
            # boundary when two sections share a page, instead of always
            # bucketing shared-page media into whichever section comes first.
            page_y_ranges: dict[int, list[float]] = {}
            if sec.page:
                page_set.add(sec.page)
                if sec.bbox:
                    page_y_ranges[sec.page] = [sec.bbox.y0, sec.bbox.y1]
            for pid in sec.content_ids:
                for p in self.paragraphs:
                    if p.id == pid:
                        child_texts.append(p.content)
                        if p.page:
                            page_set.add(p.page)
                            if p.bbox:
                                rng = page_y_ranges.setdefault(p.page, [p.bbox.y0, p.bbox.y1])
                                rng[0] = min(rng[0], p.bbox.y0)
                                rng[1] = max(rng[1], p.bbox.y1)
                        break

            # NOTE: paragraphs must be joined with a blank line, not a single
            # newline — template_filler splits sections back into individual
            # paragraphs on "\n{2,}". Joining with "\n" silently merges every
            # paragraph in a section into one block downstream.
            content = "\n\n".join(child_texts)

            sections_list.append({
                "id": sec.id,
                "type": sec.section_type if sec.section_type and sec.section_type != "uncategorized" else "other",  # None/"uncategorized" -> "other" for template_filler/frontend compatibility
                "heading": sec.heading,
                "content": content,
                "level": sec.level,
                "parent_id": sec.parent_id,
                "numbering": sec.numbering,
                "category_source": sec.category_source,
                "page_range": sorted(page_set) if page_set else [],
                "page_y_ranges": {str(k): v for k, v in page_y_ranges.items()},
            })

        # Inject references back into sections_list for template_filler.
        #
        # A PDF text block commonly merges the "References" heading with its
        # first entry into one block (tightly-spaced reference lists), which
        # makes that first entry arrive as a plain paragraph attached to the
        # References SectionElement above (sections_list already has a
        # "type": "references" entry from the loop at line 398, but it only
        # holds that one stray entry, not the full bibliography). Strip any
        # such stray entry before appending the properly-parsed, complete
        # one below -- otherwise template_filler's first-non-empty-wins
        # merge picks the incomplete stray entry (it comes first in list
        # order) and discards the real bibliography entirely.
        if self.references:
            sections_list = [s for s in sections_list if s.get("type") != "references"]
            ref_texts = [r.raw_text for r in self.references if r.raw_text.strip()]
            if ref_texts:
                sections_list.append({
                    "type": "references",
                    "heading": "References",
                    "content": "\n\n".join(ref_texts),
                    "page_range": [],
                })

        # Build tables for template_filler
        tables_list = []
        for tbl in self.tables:
            tables_list.append({
                "id": tbl.id,
                "caption": tbl.caption,
                "headers": tbl.headers,
                "rows": tbl.rows,
                "page": tbl.page,
                "bbox": [tbl.bbox.x0, tbl.bbox.y0, tbl.bbox.x1, tbl.bbox.y1] if tbl.bbox else [0, 0, 0, 0],
            })

        # Build figures for template_filler
        figures_list = []
        for fig in self.figures:
            figures_list.append({
                "id": fig.id,
                "caption": fig.caption,
                "page": fig.page,
                "bbox": [fig.bbox.x0, fig.bbox.y0, fig.bbox.x1, fig.bbox.y1] if fig.bbox else [0, 0, 0, 0],
                "width": fig.image_width,
                "height": fig.image_height,
                "ext": fig.image_ext,
                "storage_path": fig.asset_path or "",
            })

        # Build equations for template_filler
        equations_list = []
        for eq in self.equations:
            equations_list.append({
                "id": eq.id,
                "latex": eq.latex,
                "page": eq.page,
                "bbox": [eq.bbox.x0, eq.bbox.y0, eq.bbox.x1, eq.bbox.y1] if eq.bbox else [0, 0, 0, 0],
            })

        return {
            "title": self.title,
            "authors": "\n".join(author_parts),
            "sections": sections_list,
            "author_elements": author_elements,
            "tables": tables_list,
            "figures": figures_list,
            "equations": equations_list,
            "audit": self.audit.model_dump(),
        }
# ─── Transformation Plan (Reasoning Pipeline) ───────────────────────────────

class ElementMapping(BaseModel):
    """Maps a source element to a target template configuration."""
    source_element: str                 # ID of the source element (e.g. "figure_008")
    source_section: Optional[str] = None
    target_environment: str             # e.g., "figure", "table", "equation", "section"
    target_section: Optional[str] = None
    placement_strategy: Optional[str] = None  # e.g., "top_of_column", "htbp", "[t]"
    caption_source: Optional[str] = None      # Linked caption ID
    asset: Optional[str] = None               # Filename or path for the asset

class TransformationPlan(BaseModel):
    """The document transformation plan generated by the Reasoning Model."""
    mappings: list[ElementMapping] = Field(default_factory=list)
    
    # Track completion for validation
    source_coverage: float = 0.0
    is_complete: bool = False
