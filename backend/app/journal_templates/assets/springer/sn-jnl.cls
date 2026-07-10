\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{sn-jnl}[2019/11/18 Dummy Springer Nature Journal]

\LoadClass[10pt,a4paper]{article}

\RequirePackage{graphicx}
\RequirePackage{multirow}
\RequirePackage{amsmath,amssymb,amsfonts}
\RequirePackage{amsthm}
\RequirePackage{mathrsfs}
\RequirePackage{xcolor}
\RequirePackage{textcomp}
\RequirePackage{manyfoot}
\RequirePackage{booktabs}
\RequirePackage{algorithm}
\RequirePackage{algorithmicx}
\RequirePackage{algpseudocode}
\RequirePackage{listings}

\newcommand{\fnm}[1]{#1}
\newcommand{\sur}[1]{#1}
\newcommand{\orgdiv}[1]{#1}
\newcommand{\orgname}[1]{#1}
\newcommand{\city}[1]{#1}
\newcommand{\country}[1]{#1}
\newcommand{\street}[1]{#1}
\newcommand{\postcode}[1]{#1}
\newcommand{\state}[1]{#1}
\newcommand{\email}[1]{\texttt{#1}}

\makeatletter
\def\author{\@ifstar\@authorstar\@authornostar}
\def\@authorstar[#1]#2{#2}
\def\@authornostar[#1]#2{#2}

\def\affil{\@ifstar\@affilstar\@affilnostar}
\def\@affilstar[#1]#2{#2}
\def\@affilnostar[#1]#2{#2}
\makeatother

\newcommand{\keywords}[1]{\textbf{Keywords:} #1}