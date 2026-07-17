\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{interact}[2025/01/01 Robust Dummy interact class fallback]
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{article}}
\ProcessOptions\relax
\LoadClass[11pt,a4paper]{article}
\RequirePackage{amsmath,amssymb,amsfonts,amsthm}
\RequirePackage{graphicx}
\RequirePackage{geometry}
\RequirePackage{xcolor}
\RequirePackage{hyperref}

% Mock common publisher environments
\newenvironment{keywords}{\vspace{0.5em}\noindent\textbf{Keywords: }}{\par}
\newenvironment{IEEEkeywords}{\vspace{0.5em}\noindent\textbf{Keywords: }}{\par}
\newenvironment{acknowledgements}{\vspace{0.5em}\noindent\textbf{Acknowledgements: }}{\par}

% Mock common publisher commands
\newcommand{\articletype}[1]{}
\newcommand{\affiliation}[1]{\date{#1}}
\newcommand{\printcredits}{}
\newcommand{\corrauthor}[1]{}
\newcommand{\email}[1]{}
\newcommand{\address}[1]{}
\newcommand{\history}[1]{}
\newcommand{\received}[1]{}
\newcommand{\revised}[1]{}
\newcommand{\accepted}[1]{}
