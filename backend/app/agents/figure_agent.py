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
        # We don't have the actual image extracted as a file via PyMuPDF yet,
        # but we can format the block for it.
        latex_lines = []
        latex_lines.append("\\begin{figure}[htbp]")
        latex_lines.append("\\centering")
        
        image_name = figure.get("id", "image")
        latex_lines.append(f"\\includegraphics[width=\\linewidth]{{{image_name}.png}}")
        
        caption = figure.get("caption", f"Extracted figure from page {figure.get('page', '?')}.")
        # Escape underscores to prevent 'Missing $ inserted' math mode errors
        caption = caption.replace('\\_', '_').replace('_', '\\_')
        latex_lines.append(f"\\caption{{{caption}}}")
        latex_lines.append(f"\\label{{fig:{image_name}}}")
        
        latex_lines.append("\\end{figure}")
        
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(figures: list[dict]) -> str:
        """Process multiple figures."""
        if not figures:
            return ""
        return "\n\n".join([FigureAgent.process_figure(f) for f in figures])

figure_agent = FigureAgent()
