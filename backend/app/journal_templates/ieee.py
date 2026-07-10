"""IEEE journal template configuration.

Placeholders in template_code:
    {{TITLE}}         - Paper title
    {{AUTHORS}}       - IEEEauthorblock code for each author
    {{ABSTRACT}}      - Abstract text (plain, no \\begin{abstract})
    {{KEYWORDS}}      - Keywords (plain, no \\begin{IEEEkeywords})
    {{BODY}}          - All body sections (\\section{...} blocks)
    {{REFERENCES}}    - \\bibitem{} entries
"""

IEEE_CONFIG = {
    "name": "IEEE Conference",
    "journal_type": "ieee",
    "publisher": "IEEE",
    "documentclass": r"\documentclass[conference]{IEEEtran}",
    "packages": [
        "cite",
        "amsmath",
        "amssymb",
        "amsfonts",
        "algorithmic",
        "graphicx",
        "textcomp",
        "xcolor",
        "hyperref",
        "booktabs",
        "url",
    ],
    "bibliography_style": "IEEEtran",
    "citation_style": "numbered",
    "description": "IEEE Conference proceedings template with two-column layout",
    "page_layout": {
        "columns": 2,
        "font_size": "10pt",
        "paper_size": "letterpaper",
    },
    # Original IEEE template with {{PLACEHOLDERS}} for content injection
    "template_code": r"""\documentclass[conference]{IEEEtran}
\IEEEoverridecommandlockouts
% The preceding line is only needed to identify funding in the first footnote. If that is unneeded, please comment it out.
\usepackage{cite}
\usepackage{amsmath,amssymb,amsfonts}
\usepackage{algorithmic}
\usepackage{graphicx}
\usepackage{textcomp}
\usepackage{xcolor}
\usepackage{hyperref}
\usepackage{booktabs}
\def\BibTeX{{\rm B\kern-.05em{\sc i\kern-.025em b}\kern-.08em
    T\kern-.1667em\lower.7ex\hbox{E}\kern-.125emX}}
\begin{document}

\title{{{TITLE}}*\\
{\footnotesize \textsuperscript{*}Note: Sub-titles are not captured in Xplore and
should not be used}
\thanks{Identify applicable funding agency here. If none, delete this.}
}

\author{{{AUTHORS}}}

\maketitle

\begin{abstract}
{{ABSTRACT}}
\end{abstract}

\begin{IEEEkeywords}
{{KEYWORDS}}
\end{IEEEkeywords}

{{BODY}}

\begin{thebibliography}{00}
{{REFERENCES}}
\end{thebibliography}
\vspace{12pt}
\color{red}
IEEE conference templates contain guidance text for composing and formatting conference papers. Please ensure that all template text is removed from your conference paper prior to submission to the conference. Failure to remove the template text from your paper may result in your paper not being published.

\end{document}
""",
}
