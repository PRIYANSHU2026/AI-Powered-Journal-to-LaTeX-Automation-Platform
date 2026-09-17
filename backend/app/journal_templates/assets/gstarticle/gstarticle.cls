%% gstarticle.cls -- Global Science Today article class.
%%
%% Global Science Today distributes gstarticle.cls with its own author kit;
%% it is not on CTAN and so is not in Tectonic's bundle (confirmed directly:
%% "File `gstarticle.cls' not found"). Rather than rewriting the journal's
%% sample document onto a different class -- which would discard its whole
%% front-matter system and page design -- this file provides the class.
%%
%% The layout follows the description the journal's own sample gives of it:
%% "The title, author details, keywords, abbreviations, abstract and
%% publication dates span the full page width. The main article begins
%% below in two columns."
%%
%% If you have the journal's official gstarticle.cls, drop it in beside
%% this file to replace it -- the template source needs no changes either way.

\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{gstarticle}[2026/09/15 Global Science Today article class]

\DeclareOption*{\PassOptionsToClass{\CurrentOption}{article}}
\ProcessOptions\relax

\LoadClass[10pt,a4paper,twocolumn]{article}

\RequirePackage[margin=2cm,top=2.2cm,bottom=2.2cm]{geometry}
\RequirePackage{graphicx}
\RequirePackage{amsmath}
\RequirePackage{amssymb}
\RequirePackage{booktabs}
\RequirePackage{xcolor}
\RequirePackage{tikz}
\RequirePackage[numbers,round]{natbib}
\RequirePackage{titlesec}
\RequirePackage{fancyhdr}
\RequirePackage{hyperref}

% Journal palette, referenced by name from figures in the sample.
\definecolor{GSTNavy}{RGB}{16,52,96}
\definecolor{GSTTeal}{RGB}{0,140,150}

\setlength{\columnsep}{18pt}
\hypersetup{colorlinks=true,allcolors=GSTNavy}

\makeatletter

% --- Journal / article metadata ---------------------------------------
\def\gst@journalyear{}\def\gst@journalvolume{}\def\gst@articlenumber{}
\def\gst@journalissn{}\def\gst@articledoi{}\def\gst@articletype{}
\def\gst@subjectarea{}\def\gst@shorttitle{}
\newcommand{\journalyear}[1]{\gdef\gst@journalyear{#1}}
\newcommand{\journalvolume}[1]{\gdef\gst@journalvolume{#1}}
\newcommand{\articlenumber}[1]{\gdef\gst@articlenumber{#1}}
\newcommand{\journalissn}[1]{\gdef\gst@journalissn{#1}}
\newcommand{\articledoi}[1]{\gdef\gst@articledoi{#1}}
\newcommand{\articletype}[1]{\gdef\gst@articletype{#1}}
\newcommand{\subjectarea}[1]{\gdef\gst@subjectarea{#1}}
\newcommand{\shorttitle}[1]{\gdef\gst@shorttitle{#1}}

% --- Front-matter content ---------------------------------------------
% \abstract is an ENVIRONMENT in article; this journal declares it as a
% command in the preamble, so it is redefined to store its argument for
% \maketitle to typeset in the full-width block.
\def\gst@affiliations{}\def\gst@correspondence{}\def\gst@keywords{}
\def\gst@abbreviations{}\def\gst@abstract{}
\def\gst@received{}\def\gst@accepted{}\def\gst@published{}
\newcommand{\affiliations}[1]{\gdef\gst@affiliations{#1}}
\newcommand{\correspondence}[1]{\gdef\gst@correspondence{#1}}
\newcommand{\keywords}[1]{\gdef\gst@keywords{#1}}
\newcommand{\abbreviations}[1]{\gdef\gst@abbreviations{#1}}
\renewcommand{\abstract}[1]{\gdef\gst@abstract{#1}}
\newcommand{\received}[1]{\gdef\gst@received{#1}}
\newcommand{\accepted}[1]{\gdef\gst@accepted{#1}}
\newcommand{\published}[1]{\gdef\gst@published{#1}}

% --- Running heads ----------------------------------------------------
\pagestyle{fancy}
\fancyhf{}
\renewcommand{\headrulewidth}{0.4pt}
\fancyhead[L]{\footnotesize\color{GSTNavy}\gst@shorttitle}
\fancyhead[R]{\footnotesize\color{GSTNavy}Glob.\ Sci.\ Today \gst@journalyear;\ \gst@journalvolume(\gst@articlenumber)}
\fancyfoot[C]{\footnotesize\thepage}

\fancypagestyle{gsttitlepage}{%
  \fancyhf{}%
  \renewcommand{\headrulewidth}{0pt}%
  \fancyfoot[L]{\footnotesize ISSN \gst@journalissn}%
  \fancyfoot[R]{\footnotesize\thepage}}

% --- Section styling --------------------------------------------------
\titleformat{\section}{\normalfont\large\bfseries\color{GSTNavy}}{\thesection.}{0.5em}{}
\titleformat{\subsection}{\normalfont\normalsize\bfseries\color{GSTNavy}}{\thesubsection.}{0.5em}{}

% --- \maketitle: full-width front matter above the two-column body ----
\renewcommand{\maketitle}{%
  \twocolumn[{%
    \begin{center}\parbox{\textwidth}{%
      \begingroup
        \raggedright
        {\footnotesize\color{GSTNavy}\MakeUppercase{\gst@articletype}%
          \ifx\gst@subjectarea\@empty\else\ \textbar\ \gst@subjectarea\fi\par}
        \vspace{4pt}\hrule height 1pt\vspace{8pt}
        {\LARGE\bfseries\color{GSTNavy}\@title\par}
        \vspace{8pt}
        {\large\@author\par}
        \ifx\gst@affiliations\@empty\else
          \vspace{6pt}{\footnotesize\gst@affiliations\par}\fi
        \ifx\gst@correspondence\@empty\else
          \vspace{4pt}{\footnotesize\textbf{Correspondence:} \gst@correspondence\par}\fi
        \vspace{10pt}\hrule\vspace{8pt}
        \ifx\gst@abstract\@empty\else
          {\footnotesize\textbf{Abstract.} \gst@abstract\par}\vspace{5pt}\fi
        \ifx\gst@keywords\@empty\else
          {\footnotesize\textbf{Keywords:} \gst@keywords\par}\vspace{3pt}\fi
        \ifx\gst@abbreviations\@empty\else
          {\footnotesize\textbf{Abbreviations:} \gst@abbreviations\par}\vspace{3pt}\fi
        \vspace{4pt}
        {\footnotesize\color{GSTNavy}%
          \ifx\gst@received\@empty\else Received: \gst@received\quad\fi
          \ifx\gst@accepted\@empty\else Accepted: \gst@accepted\quad\fi
          \ifx\gst@published\@empty\else Published: \gst@published\fi\par}
        \ifx\gst@articledoi\@empty\else
          {\footnotesize\color{GSTNavy}DOI: \gst@articledoi\par}\fi
        \vspace{6pt}\hrule height 1pt
      \endgroup}
    \end{center}
    \vspace{10pt}
  }]%
  \thispagestyle{gsttitlepage}%
}

\makeatother

% --- gstdeclaration ---------------------------------------------------
% The journal's compliance/ethics statements: a bold run-in heading over a
% small-print paragraph.
\newenvironment{gstdeclaration}[1]
  {\par\vspace{4pt}\noindent\textbf{#1.}\ \begingroup\small}
  {\par\endgroup\vspace{2pt}}

\endinput
