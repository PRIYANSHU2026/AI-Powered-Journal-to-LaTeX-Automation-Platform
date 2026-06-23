"""Intelligent Document Parser using PyMuPDF.

Extracts text, tables, images, and layout blocks to build a structured JSON representation of the paper.
"""

import logging
import re
from pathlib import Path

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


class DocumentParser:
    """Extracts structured layout and elements from academic documents."""

    def __init__(self):
        pass

    def parse_pdf(self, pdf_path: str) -> dict:
        """Parse a PDF document into a structured JSON representation."""
        doc = fitz.open(pdf_path)
        
        blocks = []
        tables = []
        figures = []
        equations = []
        
        # We will collect text sequentially to build the document flow
        full_text_lines = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            
            # 1. Extract Tables
            # PyMuPDF 1.24.0 has find_tables()
            if hasattr(page, "find_tables"):
                page_tables = page.find_tables()
                for i, tab in enumerate(page_tables.tables):
                    table_data = tab.extract()
                    # Clean up empty cells/rows
                    cleaned_rows = []
                    for row in table_data:
                        if any(cell and str(cell).strip() for cell in row):
                            cleaned_rows.append([str(c).strip() if c else "" for c in row])
                    
                    if len(cleaned_rows) > 1:
                        tables.append({
                            "id": f"table_p{page_num+1}_{i+1}",
                            "headers": cleaned_rows[0],
                            "rows": cleaned_rows[1:],
                            "page": page_num + 1,
                            "bbox": tab.bbox,
                        })
            
            # 2. Extract Figures/Images
            image_list = page.get_images(full=True)
            for img_index, img in enumerate(image_list):
                xref = img[0]
                width = img[2]
                height = img[3]
                
                # Ignore tiny images (often icons or artifacts)
                if width > 100 and height > 100:
                    base_image = doc.extract_image(xref)
                    image_bytes = base_image["image"]
                    image_ext = base_image["ext"]
                    
                    # Look for nearby caption in text blocks
                    # Simplified heuristic: any block on the same page containing "Figure" or "Fig."
                    caption = None
                    page_dict = page.get_text("dict")
                    for block in page_dict.get("blocks", []):
                        if block.get("type") == 0:
                            block_text = ""
                            for line in block.get("lines", []):
                                for span in line.get("spans", []):
                                    block_text += span.get("text", "") + " "
                            if re.search(r'(?i)(figure|fig\.)\s*\d+', block_text):
                                caption = block_text.strip()
                                break
                    
                    # If no caption found, mark for AI generation
                    if not caption:
                        caption = "[AI CAPTION REQUIRED]"

                    # Get image position on page
                    y0 = 0
                    try:
                        rects = page.get_image_rects(xref)
                        if rects:
                            y0 = rects[0].y0
                    except Exception:
                        pass

                    figures.append({
                        "id": f"fig_p{page_num+1}_{img_index+1}",
                        "xref": xref,
                        "page": page_num + 1,
                        "y0": y0,
                        "width": width,
                        "height": height,
                        "ext": image_ext,
                        "bytes": image_bytes,
                        "caption": caption
                    })

            # 3. Extract Text Blocks
            page_dict = page.get_text("dict")
            for block in page_dict.get("blocks", []):
                # Text blocks have type == 0
                if block.get("type") == 0:
                    block_text = ""
                    for line in block.get("lines", []):
                        line_text = ""
                        for span in line.get("spans", []):
                            line_text += span.get("text", "") + " "
                        block_text += line_text.strip() + "\n"
                    
                    block_text = block_text.strip()
                    if block_text:
                        blocks.append({
                            "page": page_num + 1,
                            "bbox": block.get("bbox"),
                            "text": block_text
                        })
                        full_text_lines.append(block_text)

        doc.close()
        
        # 4. Extract Equations using heuristics on the extracted text blocks
        for b in blocks:
            text = b["text"].strip()
            # If the block looks like a display equation (ends with a number in parens, contains math symbols)
            # Math symbols: =, +, -, *, /, ∑, ∏, ∫, ∞, etc.
            is_display_math = re.search(r'\(\d+\)$|\[\d+\]$', text) and re.search(r'[=+\-*/∑∏∫∞<>]', text)
            
            # If the block has a high density of non-alphabet characters or starts with typical math commands
            has_math_commands = re.search(r'\\[a-zA-Z]+', text)
            high_math_density = sum(not c.isalnum() and not c.isspace() for c in text) > len(text) * 0.15
            
            if is_display_math or (has_math_commands and high_math_density and len(text.split('\n')) < 4):
                equations.append({
                    "id": f"eq_{len(equations)+1}",
                    "latex": text,
                    "page": b["page"]
                })
            else:
                # Basic inline math preservation: 
                # If we see isolated variables like "x =" or math symbols surrounded by spaces
                # We do not extract them into the `equations` list (which is for display),
                # but we ensure they aren't destroyed in the raw text. 
                # (PyMuPDF preserves text as-is, we just let the AI classifier know it's there).
                pass

        # Generate a flat text representation for the section classifier to use
        raw_text = "\n\n".join([b["text"] for b in blocks])

        logger.info(f"Parsed PDF: {len(tables)} tables, {len(figures)} figures, {len(equations)} equations.")

        return {
            "tables": tables,
            "figures": figures,
            "equations": equations,
            "blocks": blocks,
            "raw_text": raw_text
        }


document_parser = DocumentParser()
