"""ACM journal template configuration."""

ACM_CONFIG = {
    "name": "ACM SIGCONF",
    "journal_type": "acm",
    "publisher": "ACM",
    "documentclass": r"\documentclass[sigconf]{acmart}",
    "packages": ["graphicx", "amsmath", "booktabs", "hyperref"],
    "bibliography_style": "ACM-Reference-Format",
    "citation_style": "numbered",
    "description": "ACM SIGCONF conference proceedings template",
    "page_layout": {"columns": 2, "font_size": "10pt", "paper_size": "letterpaper"},
    "template_code": r"""\documentclass[sigconf]{acmart}

\begin{document}

\title{Paper Title}

\author{First Author}
\affiliation{
  \institution{University Name}
  \city{City}
  \country{Country}
}
\email{first@example.com}

\author{Second Author}
\affiliation{
  \institution{University Name}
  \city{City}
  \country{Country}
}
\email{second@example.com}

\begin{abstract}
Your abstract text goes here.
\end{abstract}

\begin{CCSXML}
\end{CCSXML}

\keywords{keyword1, keyword2, keyword3}

\maketitle

\section{Introduction}
Your introduction text goes here.

\section{Related Work}
Related work discussion goes here.

\section{Methodology}
Methodology description goes here.

\section{Results}
Results presentation goes here.

\section{Conclusion}
Conclusion text goes here.

\bibliographystyle{ACM-Reference-Format}
\bibliography{references}

\end{document}
""",
}
