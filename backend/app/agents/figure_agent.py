"""Figure Agent — Converts extracted figure JSON into LaTeX figure blocks."""

import logging

logger = logging.getLogger(__name__)

class FigureAgent:
    @staticmethod
    def process_figure(figure: dict) -> str:
        """Process a structured figure into a LaTeX figure block.
        
        Args:
            figure: dict with 'id', 'page', and optionally 'caption', 'image_path'.
        """
        latex_lines = []
        
        # Determine if it should be wide based on bounding box
        # Standard two-column page width is ~600, single column is ~250
        # If width > 300, it's likely a wide figure spanning both columns
        is_wide = False
        bbox = figure.get("bbox")
        if bbox and len(bbox) == 4:
            width = bbox[2] - bbox[0]
            if width > 300:
                is_wide = True
                
        env_name = "figure*" if is_wide else "figure"
        
        latex_lines.append(f"\\begin{{{env_name}}}[htbp]")
        latex_lines.append("\\centering")
        
        image_name = figure.get("id", "image")
        ext = figure.get("ext", "png")
        if ext.startswith("."): ext = ext[1:]
        latex_lines.append(f"\\includegraphics[width=\\linewidth]{{{image_name}.{ext}}}")
        
        raw_caption = figure.get("caption", f"Extracted figure from page {figure.get('page', '?')}.")
        # Strip hallucinated prefixes to prevent double-numbering (e.g. "Fig. 1. Fig. 1.")
        import re
        clean_caption = re.sub(r'^(?:(?i)fig(?:ure)?[\s.:\-]*\d+[\.\:\-]?\s*)+', '', raw_caption).strip()
        if not clean_caption:
            clean_caption = "Extracted figure."
            
        # Escape special characters in caption
        clean_caption = clean_caption.replace('\\_', '_').replace('_', '\\_')
        clean_caption = clean_caption.replace('%', '\\%').replace('$', '\\$').replace('#', '\\#').replace('&', '\\&')
        
        latex_lines.append(f"\\caption{{{clean_caption}}}")
        latex_lines.append(f"\\label{{fig:{image_name}}}")
        
        latex_lines.append(f"\\end{{{env_name}}}")
        
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(figures: list[dict]) -> str:
        """Process multiple figures."""
        if not figures:
            return ""
        return "\n\n".join([FigureAgent.process_figure(f) for f in figures])

figure_agent = FigureAgent()
