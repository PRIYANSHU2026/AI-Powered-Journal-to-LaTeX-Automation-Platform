"""Springer journal template configuration."""

SPRINGER_CONFIG = {
    "name": "Springer Journal",
    "journal_type": "springer",
    "publisher": "Springer",
    "documentclass": r"\documentclass{svjour3}",
    "packages": [
        "graphicx",
        "amsmath",
        "amssymb",
        "booktabs",
        "hyperref",
        "url",
        "natbib",
    ],
    "bibliography_style": "spbasic",
    "citation_style": "author_year",
    "description": "Springer journal article template",
    "page_layout": {"columns": 1, "font_size": "12pt", "paper_size": "a4paper"},
    "template_code": r"""\documentclass{svjour3}
\usepackage{graphicx}
\usepackage{amsmath,amssymb}
\usepackage{booktabs}
\usepackage{hyperref}
\usepackage{natbib}

\journalname{Journal Name}

\begin{document}

\title{Paper Title}

\author{First Author \and Second Author}

\institute{
F. Author \at Department, University, City, Country \\
\email{first@example.com}
\and
S. Author \at Department, University, City, Country \\
\email{second@example.com}
}

\date{Received: date / Accepted: date}

\maketitle

\begin{abstract}
Your abstract text goes here.
\keywords{keyword1 \and keyword2 \and keyword3}
\end{abstract}

\section{Introduction}
\label{sec:introduction}
Your introduction text goes here.

\section{Related Work}
\label{sec:related}
Related work discussion goes here.

\section{Methodology}
\label{sec:methodology}
Methodology description goes here.

\section{Results}
\label{sec:results}
Results presentation goes here.

\section{Conclusion}
\label{sec:conclusion}
Conclusion text goes here.

\begin{acknowledgements}
Acknowledgements text goes here.
\end{acknowledgements}

\bibliographystyle{spbasic}
\bibliography{references}

\end{document}
""",
}
