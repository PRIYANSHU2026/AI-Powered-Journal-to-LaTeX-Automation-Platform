"""Springer journal template configuration."""

SPRINGER_CONFIG = {
    # Kept aligned with the name already used by the long-standing seeded
    # DB row ("Springer Journal") so the name-based dedup in
    # app.main._seed_templates matches it instead of inserting a second,
    # separate built-in -- this config's own sn-jnl-based documentclass
    # is not available in Tectonic's bundled class list, so it must never
    # be freshly inserted as a working built-in.
    "name": "Springer Journal",
    "journal_type": "springer",
    "publisher": "Springer Nature",
    "documentclass": r"\documentclass[pdflatex,sn-mathphys-num]{sn-jnl}",
    "packages": [
        "graphicx",
        "multirow",
        "amsmath",
        "amssymb",
        "amsfonts",
        "amsthm",
        "mathrsfs",
        "xcolor",
        "textcomp",
        "manyfoot",
        "booktabs",
        "algorithm",
        "algorithmicx",
        "algpseudocode",
        "listings"
    ],
    "bibliography_style": "sn-mathphys-num",
    "citation_style": "numbered",
    "description": "Springer Nature (sn-jnl) template for journals",
    "page_layout": {"columns": 1, "font_size": "10pt", "paper_size": "a4paper"},
    "knowledge_graph": {
        "document_class": r"\documentclass[pdflatex,sn-mathphys-num]{sn-jnl}",
        "publisher": "Springer Nature",
        "packages": [
            "graphicx", "multirow", "amsmath", "amssymb", "amsfonts",
            "amsthm", "mathrsfs", "xcolor", "textcomp", "manyfoot",
            "booktabs", "algorithm", "algorithmicx", "algpseudocode", "listings"
        ],
        "bibliography_style": "sn-mathphys-num",
        "citation_style": "numbered",
        "sections": [],
        "required_sections": ["Abstract", "Introduction", "Conclusion", "References"],
        "environments": ["figure", "table", "equation", "itemize", "enumerate"],
        "custom_commands": [],
        "input_dependencies": [],
        "file_listing": [],
        "features": {
            "has_abstract": True,
            "has_keywords": True,
            "has_appendix": True,
            "has_acknowledgements": True
        },
        "llm_extracted_rules": {
            "author_block_structure": "Use \\author*[1,2]{Name} for corresponding authors, \\author[1]{Name} for others. Use \\affil[1]{...} for affiliations. Do not use \\IEEEauthorblockN.",
            "affiliation_formatting": "Use \\affil[num]{orgdiv={Dept}, orgname={Univ}, city={City}, country={Country}}.",
            "abstract_rules": "Abstract must be a single paragraph using \\abstract{...}. No bullets, figures, or equations.",
            "keyword_formatting": "Comma-separated list inside \\keywords{...}. No numbering.",
            "heading_styles": "Standard \\section, \\subsection. Do not change capitalization.",
            "font_specifications": "Defaults to template. No manual font commands.",
            "column_layout": "Single column layout enforced by sn-jnl.",
            "margin_specifications": "Predefined by sn-jnl. Do not alter.",
            "figure_placement_rules": "Use \\begin{figure} without [htbp] placement specifiers. Captions above or below as per template.",
            "table_placement_rules": "Use \\begin{table} without [htbp]. Do not generate tabular content directly in text.",
            "caption_formatting": "Use \\caption{...}. No manual bolding of labels.",
            "equation_formatting": "Use \\begin{equation}...\\end{equation} for display math.",
            "reference_formatting": "Use standard \\bibitem or BibTeX with sn-mathphys-num."
        },
        "analyzed_at": "inbuilt"
    },
    "template_code": r"""\documentclass[pdflatex,sn-mathphys-num]{sn-jnl}

\usepackage{graphicx}
\usepackage{multirow}
\usepackage{amsmath,amssymb,amsfonts}
\usepackage{amsthm}
\usepackage{mathrsfs}
\usepackage[title]{appendix}
\usepackage{xcolor}
\usepackage{textcomp}
\usepackage{manyfoot}
\usepackage{booktabs}
\usepackage{algorithm}
\usepackage{algorithmicx}
\usepackage{algpseudocode}
\usepackage{listings}

\theoremstyle{thmstyleone}
\newtheorem{theorem}{Theorem}
\newtheorem{proposition}[theorem]{Proposition}

\theoremstyle{thmstyletwo}
\newtheorem{example}{Example}
\newtheorem{remark}{Remark}

\theoremstyle{thmstylethree}
\newtheorem{definition}{Definition}

\raggedbottom

\begin{document}

\title[{{TITLE}}]{{{TITLE}}}

{{AUTHORS}}

\abstract{{{ABSTRACT}}}

\keywords{{{KEYWORDS}}}

\maketitle

{{BODY}}

\begin{thebibliography}{99}
{{REFERENCES}}
\end{thebibliography}

\end{document}
""",
}
