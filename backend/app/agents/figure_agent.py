"""Figure Agent — Converts extracted figure JSON into LaTeX figure blocks."""

import logging

logger = logging.getLogger(__name__)


def figure_label_key(figure: dict) -> str:
    """Stable, always-unique label suffix for \\label{fig:<key>} — driven
    by Python object identity, NOT the figure's 'id' field. That field is
    unreliable for this purpose two ways: template_filler.py's
    _get_actual_image_name rewrites it in place to match a real uploaded
    filename (so a \\ref{} computed before that rewrite and a \\label{}
    emitted after it could otherwise disagree), and multiple figures from
    extraction can share the same missing/empty id (a plain `.get("id",
    default)` fallback only kicks in when the key is absent, not when it's
    present-but-falsy) — which previously collapsed them onto the same
    \\label{fig:image}, made template_filler.py's placed-media dedup treat
    them as the same figure, and silently dropped all but the first.
    Object identity sidesteps both problems: invariant across any mutation
    of the dict's other fields, and guaranteed distinct per figure.
    """
    return str(id(figure))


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
        
        # `or`, not `.get("id", "image")`: the latter only falls back when
        # the key is missing, not when it's present but empty -- which
        # produced \includegraphics{.png} (an empty filename) and a hard
        # "Image inclusion failed" compile error for exactly the kind of
        # id-less figure this file's figure_label_key already had to guard
        # against for labeling.
        image_name = figure.get("id") or "image"
        ext = figure.get("ext", "png")
        if ext.startswith("."): ext = ext[1:]
        latex_lines.append(f"\\includegraphics[width=\\linewidth]{{{image_name}.{ext}}}")
        
        raw_caption = figure.get("caption", f"Extracted figure from page {figure.get('page', '?')}.")
        # Strip hallucinated prefixes to prevent double-numbering (e.g. "Fig. 1. Fig. 1.")
        import re
        clean_caption = re.sub(r'^(?:fig(?:ure)?[\s.:\-]*\d+[\.\:\-]?\s*)+', '', raw_caption, flags=re.IGNORECASE).strip()
        if not clean_caption:
            clean_caption = "Extracted figure."
            
        # Escape special characters in caption
        clean_caption = clean_caption.replace('\\_', '_').replace('_', '\\_')
        clean_caption = clean_caption.replace('%', '\\%').replace('$', '\\$').replace('#', '\\#').replace('&', '\\&')
        
        latex_lines.append(f"\\caption{{{clean_caption}}}")
        latex_lines.append(f"\\label{{fig:{figure_label_key(figure)}}}")
        
        latex_lines.append(f"\\end{{{env_name}}}")
        
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(figures: list[dict]) -> str:
        """Process multiple figures."""
        if not figures:
            return ""
        return "\n\n".join([FigureAgent.process_figure(f) for f in figures])

figure_agent = FigureAgent()
