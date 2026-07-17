\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{interact}[2017/08/01 Dummy Taylor & Francis interact class]

% Pass all options to article class
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{article}}
\ProcessOptions\relax

% Load the standard article class as the base
\LoadClass[11pt,a4paper]{article}

% Define custom commands used by the interact template so they don't crash
\newcommand{\articletype}[1]{}
\newcommand{\affiliation}[1]{\date{#1}}
\newcommand{\printcredits}{}

\RequirePackage{amsmath}
\RequirePackage{amsthm}
\RequirePackage{graphicx}
