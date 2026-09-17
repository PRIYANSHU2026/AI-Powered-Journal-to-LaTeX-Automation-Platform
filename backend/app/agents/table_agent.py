"""Table Agent — Converts extracted tabular JSON into LaTeX tabular syntax."""

import logging

logger = logging.getLogger(__name__)

def table_label_key(table: dict) -> str:
    """The label suffix a table will render as \\label{tab:<key>} — shared
    with template_filler.py so an inline "Table 2" mention in body text can
    be rewritten into a \\ref{} that actually matches. Tables aren't always
    given a stable 'id' by extraction, so this falls back to the table
    dict's own object identity — stable and unique for the one document
    generation run that matters. Uses `or`, not `.get("id", default)`:
    the latter only falls back when the key is MISSING, not when it's
    present but falsy (e.g. an empty string), which multiple tables can
    share and collide on.
    """
    return str(table.get("id") or id(table))


class TableAgent:
    @staticmethod
    def process_table(table: dict) -> str:
        """Process a structured table into a LaTeX table block.

        Args:
            table: dict with 'headers' (list) and 'rows' (list of lists).
        """
        headers = table.get("headers", [])
        rows = table.get("rows", [])
        label = table_label_key(table)

        if not headers and not rows:
            # Extraction found this table but couldn't parse any
            # headers/rows out of it (e.g. an unusual layout OCR/parsing
            # didn't handle). Previously this returned "" and the table
            # vanished from the document entirely while still being
            # counted as "extracted" by the compile Validation Gate,
            # surfacing as a confusing "missing table" error with no way
            # to tell WHICH table or why. Emit a minimal placeholder
            # instead — visible, honest about what happened, and still
            # counted correctly on both sides of that check.
            raw_caption = table.get('caption', f"Table from page {table.get('page', '?')}")
            safe_caption = raw_caption.replace('\\', '').replace('_', '\\_').replace('%', '\\%').replace('$', '\\$').replace('#', '\\#').replace('&', '\\&')
            return (
                "\\begin{table}[htbp]\n\\centering\n"
                f"\\caption{{{safe_caption}}}\n"
                f"\\label{{tab:{label}}}\n"
                "\\textit{[Table content could not be automatically extracted — please add it manually.]}\n"
                "\\end{table}"
            )

        # Determine number of columns
        num_cols = len(headers) if headers else len(rows[0])
        col_format = "l" * num_cols
        
        # Determine if it should be wide based on bounding box
        is_wide = False
        bbox = table.get("bbox")
        if bbox and len(bbox) == 4:
            width = bbox[2] - bbox[0]
            if width > 300:
                is_wide = True
                
        env_name = "table*" if is_wide else "table"
        
        latex_lines = []
        latex_lines.append(f"\\begin{{{env_name}}}[htbp]")
        latex_lines.append("\\centering")
        
        raw_caption = table.get('caption', f"Table from page {table.get('page', '?')}")
        # Strip hallucinated prefixes to prevent double-numbering (e.g. "Table I. Table I.")
        import re
        clean_caption = re.sub(r'^(?:table[\s.:\-]*[IVXLCDM\d]+[\.\:\-]?\s*)+', '', raw_caption, flags=re.IGNORECASE).strip()
        if not clean_caption:
            clean_caption = "Extracted table."
            
        # Escape special characters in caption
        clean_caption = clean_caption.replace('\\_', '_').replace('_', '\\_')
        clean_caption = clean_caption.replace('%', '\\%').replace('$', '\\$').replace('#', '\\#').replace('&', '\\&')
        
        latex_lines.append(f"\\caption{{{clean_caption}}}")
        latex_lines.append(f"\\label{{tab:{label}}}")

        tabular_lines = []
        tabular_lines.append(f"\\begin{{tabular}}{{{col_format}}}")
        tabular_lines.append("\\toprule")

        if headers:
            header_row_parts = []
            for h in headers:
                text = str(h).strip()
                # Replace newlines with spaces to prevent par mode breaks
                text = text.replace("\n", " ").replace("\r", " ")
                text = text.replace("\\", "\\textbackslash{}")
                text = text.replace("&", "\\&").replace("%", "\\%").replace("$", "\\$").replace("#", "\\#").replace("_", "\\_")
                header_row_parts.append(text)
            header_row = " & ".join(header_row_parts)
            tabular_lines.append(f"{header_row} \\\\")
            tabular_lines.append("\\midrule")

        for row in rows:
            clean_row = []
            for cell in row:
                if cell is None:
                    clean_row.append("")
                else:
                    text = str(cell).strip()
                    # Replace newlines with spaces to prevent par mode breaks
                    text = text.replace("\n", " ").replace("\r", " ")
                    # Escape special LaTeX characters
                    text = text.replace("\\", "\\textbackslash{}")
                    text = text.replace("&", "\\&").replace("%", "\\%").replace("$", "\\$").replace("#", "\\#").replace("_", "\\_")
                    clean_row.append(text)

            # Validate column count consistency
            if len(clean_row) > num_cols:
                clean_row = clean_row[:num_cols]
            elif len(clean_row) < num_cols:
                clean_row.extend([""] * (num_cols - len(clean_row)))

            tabular_lines.append(f"{{}} {' & '.join(clean_row)} \\\\")

        tabular_lines.append("\\bottomrule")
        tabular_lines.append("\\end{tabular}")
        tabular_body = "\n".join(tabular_lines)

        # \resizebox{\columnwidth}{!}{...} unconditionally STRETCHES the table
        # to exactly \columnwidth wide — a narrow, few-column table that
        # already fits gets blown up to fill the whole column instead of
        # being left alone. Only resize (shrink) when the table is actually
        # wider than the column. \@tempdima is LaTeX's own scratch dimension
        # register, so this needs no \newlength declaration (which would
        # collide across tables) and no extra package.
        latex_lines.append("\\makeatletter")
        latex_lines.append(f"\\settowidth{{\\@tempdima}}{{{tabular_body}}}")
        latex_lines.append("\\ifdim\\@tempdima>\\columnwidth")
        latex_lines.append("\\resizebox{\\columnwidth}{!}{%")
        latex_lines.append(tabular_body)
        latex_lines.append("}")
        latex_lines.append("\\else")
        latex_lines.append(tabular_body)
        latex_lines.append("\\fi")
        latex_lines.append("\\makeatother")
        latex_lines.append(f"\\end{{{env_name}}}")

        return "\n".join(latex_lines)

    @staticmethod
    def process_all(tables: list[dict]) -> str:
        """Process multiple tables."""
        if not tables:
            return ""
        return "\n\n".join([TableAgent.process_table(t) for t in tables])

table_agent = TableAgent()
