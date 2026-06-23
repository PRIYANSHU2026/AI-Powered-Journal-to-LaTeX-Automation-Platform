"""Elsevier journal template configuration."""

ELSEVIER_CONFIG = {
    "name": "Elsevier Journal",
    "journal_type": "elsevier",
    "publisher": "Elsevier",
    "documentclass": r"\documentclass[preprint,12pt]{elsarticle}",
    "packages": ["graphicx", "amsmath", "amssymb", "booktabs", "hyperref", "lineno"],
    "bibliography_style": "elsarticle-num",
    "citation_style": "numbered",
    "description": "Elsevier journal article template with preprint format",
    "page_layout": {"columns": 1, "font_size": "12pt", "paper_size": "a4paper"},
    "template_code": r"""\documentclass[preprint,12pt]{elsarticle}
\usepackage{graphicx}
\usepackage{amsmath,amssymb}
\usepackage{booktabs}
\usepackage{hyperref}
\usepackage{lineno}

\journal{Journal Name}

\begin{document}

\begin{frontmatter}

\title{Paper Title}

\author[inst1]{First Author}
\ead{first@example.com}
\author[inst2]{Second Author}
\ead{second@example.com}

\affiliation[inst1]{organization={Department, University},
  city={City}, country={Country}}
\affiliation[inst2]{organization={Department, University},
  city={City}, country={Country}}

\begin{abstract}
Your abstract text goes here.
\end{abstract}

\begin{keyword}
keyword1 \sep keyword2 \sep keyword3
\end{keyword}

\end{frontmatter}

\linenumbers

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

\section*{Acknowledgements}
Acknowledgements text goes here.

\bibliographystyle{elsarticle-num}
\bibliography{references}

\end{document}
""",
}
