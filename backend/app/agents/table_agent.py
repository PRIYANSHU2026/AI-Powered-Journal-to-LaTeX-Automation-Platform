"""Table Agent — Converts extracted tabular JSON into LaTeX tabular syntax."""

import logging

logger = logging.getLogger(__name__)

class TableAgent:
    @staticmethod
    def process_table(table: dict) -> str:
        """Process a structured table into a LaTeX table block.
        
        Args:
            table: dict with 'headers' (list) and 'rows' (list of lists).
        """
        headers = table.get("headers", [])
        rows = table.get("rows", [])
        
        if not headers and not rows:
            return ""
            
        # Determine number of columns
        num_cols = len(headers) if headers else len(rows[0])
        col_format = "l" * num_cols
        
        latex_lines = []
        latex_lines.append("\\begin{table}[htbp]")
        latex_lines.append("\\centering")
        latex_lines.append(f"\\caption{{Table from page {table.get('page', '?')}}}")
        latex_lines.append(f"\\begin{{tabular}}{{{col_format}}}")
        latex_lines.append("\\toprule")
        
        if headers:
            header_row_parts = []
            for h in headers:
                text = str(h).strip()
                text = text.replace("\\", "\\textbackslash{}")
                text = text.replace("&", "\\&").replace("%", "\\%").replace("$", "\\$").replace("#", "\\#").replace("_", "\\_")
                header_row_parts.append(text)
            header_row = " & ".join(header_row_parts)
            latex_lines.append(f"{header_row} \\\\")
            latex_lines.append("\\midrule")
            
        for row in rows:
            clean_row = []
            for cell in row:
                if cell is None:
                    clean_row.append("")
                else:
                    text = str(cell).strip()
                    # Escape special LaTeX characters
                    text = text.replace("\\", "\\textbackslash{}")
                    text = text.replace("&", "\\&").replace("%", "\\%").replace("$", "\\$").replace("#", "\\#").replace("_", "\\_")
                    clean_row.append(text)
            latex_lines.append(f"{{}} {' & '.join(clean_row)} \\\\")
            
        latex_lines.append("\\bottomrule")
        latex_lines.append("\\end{tabular}")
        latex_lines.append("\\end{table}")
        
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(tables: list[dict]) -> str:
        """Process multiple tables."""
        if not tables:
            return ""
        return "\n\n".join([TableAgent.process_table(t) for t in tables])

table_agent = TableAgent()
