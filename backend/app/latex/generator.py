"""LaTeX code generator using Jinja2 templates."""

import logging
from typing import Any

from jinja2 import Environment, BaseLoader

logger = logging.getLogger(__name__)

# Base LaTeX template with Jinja2 placeholders
LATEX_TEMPLATE = r"""{{ documentclass }}

% Packages
{% for pkg in packages %}
\usepackage{{ '{' }}{{ pkg }}{{ '}' }}
{% endfor %}

{% if extra_preamble %}
{{ extra_preamble }}
{% endif %}

{% if title %}
\title{{ '{' }}{{ title }}{{ '}' }}
{% endif %}

{% if authors %}
{{ author_block }}
{% endif %}

{% if date %}
\date{{ '{' }}{{ date }}{{ '}' }}
{% endif %}

\begin{document}

{% if title %}
\maketitle
{% endif %}

{% if abstract %}
\begin{abstract}
{{ abstract }}
\end{abstract}
{% endif %}

{% if keywords %}
\begin{IEEEkeywords}
{{ keywords | join(', ') }}
\end{IEEEkeywords}
{% endif %}

{% for section in sections %}
\section{{ '{' }}{{ section.heading }}{{ '}' }}
\label{{ '{' }}sec:{{ section.type }}{{ '}' }}
{{ section.content }}

{% for subsec in section.subsections %}
\subsection{{ '{' }}{{ subsec.heading }}{{ '}' }}
{{ subsec.content }}
{% endfor %}

{% endfor %}

{% if acknowledgments %}
\section*{Acknowledgments}
{{ acknowledgments }}
{% endif %}

{% if bibliography_style %}
\bibliographystyle{{ '{' }}{{ bibliography_style }}{{ '}' }}
\bibliography{{ '{' }}references{{ '}' }}
{% endif %}

\end{document}
"""


class LatexGenerator:
    """Generates LaTeX code from structured content using templates."""

    def __init__(self):
        self.env = Environment(loader=BaseLoader())

    def generate(self, sections_data: dict, template_config: dict) -> str:
        """Generate complete LaTeX document from structured data."""
        # Build template variables
        variables = self._build_variables(sections_data, template_config)

        # Render template
        template = self.env.from_string(LATEX_TEMPLATE)
        latex_code = template.render(**variables)

        # Clean up extra whitespace
        lines = latex_code.split("\n")
        cleaned = []
        prev_empty = False
        for line in lines:
            is_empty = not line.strip()
            if is_empty and prev_empty:
                continue
            cleaned.append(line)
            prev_empty = is_empty

        return "\n".join(cleaned)

    def _build_variables(self, sections_data: dict, template_config: dict) -> dict:
        """Build template variables from sections data and template config."""
        # Default packages
        default_packages = [
            "graphicx",
            "amsmath",
            "amssymb",
            "booktabs",
            "hyperref",
            "url",
            "cite",
        ]

        template_packages = template_config.get("packages", [])
        all_packages = list(dict.fromkeys(template_packages + default_packages))

        # Build author block based on template type
        authors = sections_data.get("authors", [])
        author_block = self._build_author_block(authors, template_config.get("journal_type", "ieee"))

        return {
            "documentclass": template_config.get("documentclass", r"\documentclass[conference]{IEEEtran}"),
            "packages": all_packages,
            "extra_preamble": template_config.get("extra_preamble", ""),
            "title": sections_data.get("title", "Research Paper Title"),
            "authors": authors,
            "author_block": author_block,
            "date": sections_data.get("date", ""),
            "abstract": sections_data.get("abstract", ""),
            "keywords": sections_data.get("keywords", []),
            "sections": sections_data.get("sections", []),
            "acknowledgments": sections_data.get("acknowledgments", ""),
            "bibliography_style": template_config.get("bibliography_style", "IEEEtran"),
        }

    def _build_author_block(self, authors: list, journal_type: str) -> str:
        """Build the author block based on journal type."""
        if not authors:
            return r"\author{Author Name \\ \textit{Affiliation} \\ email@example.com}"

        if journal_type == "ieee":
            author_parts = []
            for author in authors:
                if isinstance(author, dict):
                    name = author.get("name", "")
                    affiliation = author.get("affiliation", "")
                    email = author.get("email", "")
                    author_parts.append(
                        f"{name} \\\\ \\textit{{{affiliation}}} \\\\ {email}"
                    )
                else:
                    author_parts.append(str(author))
            return "\\author{" + " \\and ".join(author_parts) + "}"

        elif journal_type == "acm":
            blocks = []
            for author in authors:
                if isinstance(author, dict):
                    blocks.append(
                        f"\\author{{{author.get('name', '')}}}\n"
                        f"\\affiliation{{\\institution{{{author.get('affiliation', '')}}}}}\n"
                        f"\\email{{{author.get('email', '')}}}"
                    )
            return "\n".join(blocks)

        else:
            # Generic author block
            if all(isinstance(a, str) for a in authors):
                return "\\author{" + " \\and ".join(authors) + "}"
            return "\\author{Author}"

    def generate_figure(
        self,
        image_path: str,
        caption: str,
        label: str,
        width: str = "\\columnwidth",
        placement: str = "htbp",
    ) -> str:
        """Generate a LaTeX figure environment."""
        return (
            f"\\begin{{figure}}[{placement}]\n"
            f"\\centering\n"
            f"\\includegraphics[width={width}]{{{image_path}}}\n"
            f"\\caption{{{caption}}}\n"
            f"\\label{{{label}}}\n"
            f"\\end{{figure}}"
        )

    def generate_table(
        self,
        headers: list[str],
        rows: list[list[str]],
        caption: str = "",
        label: str = "",
    ) -> str:
        """Generate a LaTeX table with booktabs."""
        col_spec = " ".join(["l"] * len(headers))
        header_row = " & ".join(headers) + " \\\\"
        data_rows = "\n".join(
            [" & ".join(row) + " \\\\" for row in rows]
        )

        table = (
            f"\\begin{{table}}[htbp]\n"
            f"\\centering\n"
        )
        if caption:
            table += f"\\caption{{{caption}}}\n"
        if label:
            table += f"\\label{{{label}}}\n"
        table += (
            f"\\begin{{tabular}}{{{col_spec}}}\n"
            f"\\toprule\n"
            f"{header_row}\n"
            f"\\midrule\n"
            f"{data_rows}\n"
            f"\\bottomrule\n"
            f"\\end{{tabular}}\n"
            f"\\end{{table}}"
        )
        return table


latex_generator = LatexGenerator()
