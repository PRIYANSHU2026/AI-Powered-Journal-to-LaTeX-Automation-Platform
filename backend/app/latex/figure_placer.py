"""Automatic figure placement in LaTeX documents."""

import re
import logging

logger = logging.getLogger(__name__)


class FigurePlacer:
    """Automatically matches figure references in text and inserts LaTeX figure environments."""

    # Patterns to detect figure references in text
    FIGURE_PATTERNS = [
        r"(?:Figure|Fig\.?)\s*(\d+)",
        r"(?:figure|fig\.?)\s*(\d+)",
        r"(?:as\s+shown\s+in\s+)(?:Figure|Fig\.?)\s*(\d+)",
        r"(?:see\s+)(?:Figure|Fig\.?)\s*(\d+)",
    ]

    def find_figure_references(self, text: str) -> list[dict]:
        """Find all figure references in text."""
        references = []
        seen_numbers = set()

        for pattern in self.FIGURE_PATTERNS:
            for match in re.finditer(pattern, text):
                fig_num = int(match.group(1))
                if fig_num not in seen_numbers:
                    seen_numbers.add(fig_num)
                    # Find which section this reference appears in
                    context_start = max(0, match.start() - 200)
                    context = text[context_start:match.start()]

                    references.append({
                        "figure_number": fig_num,
                        "position": match.start(),
                        "context": context,
                    })

        return sorted(references, key=lambda x: x["figure_number"])

    def place_figures(
        self,
        latex_content: str,
        images: list[dict],
    ) -> str:
        """
        Insert figure environments into LaTeX content.

        Args:
            latex_content: The LaTeX source code
            images: List of dicts with keys: path, caption, label, figure_number
        """
        if not images:
            return latex_content

        # Map images by figure number
        image_map = {}
        for i, img in enumerate(images):
            fig_num = img.get("figure_number", i + 1)
            image_map[fig_num] = img

        # Find figure references and insert figure environments after the paragraph
        lines = latex_content.split("\n")
        result_lines = []
        inserted_figures = set()

        for i, line in enumerate(lines):
            result_lines.append(line)

            # Check if this line contains a figure reference
            for pattern in self.FIGURE_PATTERNS:
                match = re.search(pattern, line)
                if match:
                    fig_num = int(match.group(1))
                    if fig_num in image_map and fig_num not in inserted_figures:
                        img = image_map[fig_num]
                        # Insert figure after this paragraph (next empty line or section)
                        figure_code = self._generate_figure_env(
                            path=img.get("path", f"figures/figure{fig_num}"),
                            caption=img.get("caption", f"Figure {fig_num}"),
                            label=img.get("label", f"fig:{fig_num}"),
                            width=img.get("width", "\\columnwidth"),
                        )
                        result_lines.append("")
                        result_lines.append(figure_code)
                        result_lines.append("")
                        inserted_figures.add(fig_num)

        # Append any remaining images not matched by references
        for fig_num, img in sorted(image_map.items()):
            if fig_num not in inserted_figures:
                figure_code = self._generate_figure_env(
                    path=img.get("path", f"figures/figure{fig_num}"),
                    caption=img.get("caption", f"Figure {fig_num}"),
                    label=img.get("label", f"fig:{fig_num}"),
                    width=img.get("width", "\\columnwidth"),
                )
                # Insert before \end{document}
                end_doc_idx = None
                for j in range(len(result_lines) - 1, -1, -1):
                    if "\\end{document}" in result_lines[j]:
                        end_doc_idx = j
                        break
                if end_doc_idx is not None:
                    result_lines.insert(end_doc_idx, figure_code + "\n")
                else:
                    result_lines.append(figure_code)

        return "\n".join(result_lines)

    def _generate_figure_env(
        self,
        path: str,
        caption: str,
        label: str,
        width: str = "\\columnwidth",
        placement: str = "htbp",
    ) -> str:
        """Generate a LaTeX figure environment string."""
        return (
            f"\\begin{{figure}}[{placement}]\n"
            f"\\centering\n"
            f"\\includegraphics[width={width}]{{{path}}}\n"
            f"\\caption{{{caption}}}\n"
            f"\\label{{{label}}}\n"
            f"\\end{{figure}}"
        )


figure_placer = FigurePlacer()
