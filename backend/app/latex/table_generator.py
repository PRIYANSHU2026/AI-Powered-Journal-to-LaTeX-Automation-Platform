"""Table conversion to LaTeX tabular code."""

import logging
import re

logger = logging.getLogger(__name__)


class TableGenerator:
    """Converts extracted table data into LaTeX tabular environments."""

    def from_list(
        self,
        headers: list[str],
        rows: list[list[str]],
        caption: str = "",
        label: str = "",
        use_booktabs: bool = True,
    ) -> str:
        """Generate LaTeX table from lists of headers and rows."""
        num_cols = len(headers)
        col_spec = " ".join(["l"] * num_cols)

        header_row = " & ".join(self._escape_latex(h) for h in headers) + " \\\\"
        data_rows = []
        for row in rows:
            # Pad row if needed
            padded = row + [""] * (num_cols - len(row))
            data_rows.append(
                " & ".join(self._escape_latex(cell) for cell in padded[:num_cols]) + " \\\\"
            )

        if use_booktabs:
            top_rule = "\\toprule"
            mid_rule = "\\midrule"
            bot_rule = "\\bottomrule"
        else:
            top_rule = "\\hline"
            mid_rule = "\\hline"
            bot_rule = "\\hline"

        lines = ["\\begin{table}[htbp]", "\\centering"]
        if caption:
            lines.append(f"\\caption{{{caption}}}")
        if label:
            lines.append(f"\\label{{{label}}}")
        lines.append(f"\\begin{{tabular}}{{{col_spec}}}")
        lines.append(top_rule)
        lines.append(header_row)
        lines.append(mid_rule)
        lines.extend(data_rows)
        lines.append(bot_rule)
        lines.append("\\end{tabular}")
        lines.append("\\end{table}")

        return "\n".join(lines)

    def from_csv_text(self, csv_text: str, caption: str = "", label: str = "") -> str:
        """Convert CSV-like text to a LaTeX table."""
        lines = [l.strip() for l in csv_text.strip().split("\n") if l.strip()]
        if not lines:
            return ""

        # Try to detect delimiter
        delimiter = ","
        if "\t" in lines[0]:
            delimiter = "\t"
        elif "|" in lines[0]:
            delimiter = "|"

        headers = [h.strip().strip('"') for h in lines[0].split(delimiter)]
        rows = []
        for line in lines[1:]:
            cells = [c.strip().strip('"') for c in line.split(delimiter)]
            rows.append(cells)

        return self.from_list(headers, rows, caption, label)

    def from_markdown_table(self, markdown: str, caption: str = "", label: str = "") -> str:
        """Convert a Markdown table to LaTeX."""
        lines = [l.strip() for l in markdown.strip().split("\n") if l.strip()]
        if len(lines) < 2:
            return ""

        # Parse header
        headers = [h.strip() for h in lines[0].split("|") if h.strip()]

        # Skip separator line (--- | --- | ---)
        rows = []
        for line in lines[2:]:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if cells:
                rows.append(cells)

        return self.from_list(headers, rows, caption, label)

    def _escape_latex(self, text: str) -> str:
        """Escape special LaTeX characters in table cell text."""
        special_chars = {
            "&": "\\&",
            "%": "\\%",
            "$": "\\$",
            "#": "\\#",
            "_": "\\_",
            "~": "\\textasciitilde{}",
            "^": "\\textasciicircum{}",
        }
        for char, replacement in special_chars.items():
            # Don't escape & since we use it as column separator
            if char == "&":
                continue
            text = text.replace(char, replacement)
        return text


table_generator = TableGenerator()
