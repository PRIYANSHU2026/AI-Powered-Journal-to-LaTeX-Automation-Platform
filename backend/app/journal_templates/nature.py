"""Nature journal template configuration."""

NATURE_CONFIG = {
    "name": "Nature",
    "journal_type": "nature",
    "publisher": "Nature Publishing Group",
    "documentclass": r"\documentclass[12pt]{article}",
    "packages": ["graphicx", "amsmath", "amssymb", "booktabs", "hyperref", "natbib", "geometry"],
    "bibliography_style": "naturemag",
    "citation_style": "numbered_superscript",
    "description": "Nature-style manuscript template",
    "page_layout": {"columns": 1, "font_size": "12pt", "paper_size": "a4paper"},
    "extra_preamble": r"""
\geometry{margin=1in}
\linespread{1.6}
""",
    "template_code": r"""\documentclass[12pt]{article}
\usepackage{graphicx}
\usepackage{amsmath,amssymb}
\usepackage{booktabs}
\usepackage{hyperref}
\usepackage{natbib}
\usepackage{geometry}

\geometry{margin=1in}
\linespread{1.6}

\begin{document}

\title{Paper Title}
\author{First Author$^{1}$ \& Second Author$^{2}$}
\date{}
\maketitle

\noindent
$^{1}$Department, University, City, Country \\
$^{2}$Department, University, City, Country \\

\begin{abstract}
Your abstract text goes here. Nature abstracts are typically 150-200 words and should not contain references.
\end{abstract}

\section*{Introduction}
Your introduction text goes here.

\section*{Results}
Results presentation goes here.

\section*{Discussion}
Discussion text goes here.

\section*{Methods}
Methods description goes here.

\section*{Acknowledgements}
Acknowledgements text goes here.

\section*{Author Contributions}
Author contributions statement goes here.

\section*{Competing Interests}
The authors declare no competing interests.

% This template used \bibliographystyle{naturemag}\bibliography{references},
% but this pipeline has no .bib file to give BibTeX -- it extracts reference
% TEXT from the user's manuscript and assembles it here. Two things went
% wrong with the BibTeX form: there is no {{REFERENCES}} slot, so every
% extracted reference was silently dropped from the document, and natbib
% (loaded above) validated the author-year \bibstyle written to the .aux
% against numeric citations and aborted with "Bibliography not compatible
% with author-year citations". An inline thebibliography, as every other
% built-in template here uses, resolves both.
\begin{thebibliography}{00}
{{REFERENCES}}
\end{thebibliography}

\end{document}
""",
}
