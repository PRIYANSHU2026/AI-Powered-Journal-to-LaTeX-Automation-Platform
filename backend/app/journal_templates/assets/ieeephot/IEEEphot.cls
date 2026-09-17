%% IEEEphot.cls -- IEEE Photonics Journal document class.
%%
%% The IEEE Photonics Journal's own IEEEphot.cls is distributed by IEEE with
%% its author kit and is not on CTAN, so it is not in Tectonic's bundle
%% (confirmed directly: "File `IEEEphot.cls' not found"). Rather than
%% rewriting the journal's sample document to use a different class -- which
%% changes the author's front matter and the entire page design -- this file
%% provides the class itself, built on IEEEtran's real journal mode.
%%
%% IEEEtran IS in the bundle and is the engine behind every IEEE journal
%% layout, so the two-column measure, title block, section/caption styles,
%% IEEEeqnarray family, \IEEEmembership, \IEEEproof and IEEEkeywords all
%% come from IEEE's own class rather than being approximated. Only the
%% handful of commands specific to the Photonics Journal author kit
%% (\jvol, \jnum, \jmonth, \pubyear, \affil, \doiinfo, receivedinfo) are
%% defined here.
%%
%% If you have IEEE's official IEEEphot.cls, drop it in beside this file to
%% replace it -- the template source needs no changes either way.

\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{IEEEphot}[2026/09/15 IEEE Photonics Journal class built on IEEEtran]

% Pass any class options straight through to IEEEtran.
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{IEEEtran}}
\ProcessOptions\relax

\LoadClass[journal]{IEEEtran}

\RequirePackage{graphicx}
\RequirePackage{amsmath}
\RequirePackage{amssymb}
\RequirePackage{cite}

\makeatletter

% --- Journal issue metadata -------------------------------------------
% Stored and shown in the running-head area; the real journal fills these
% in at production time, so they carry no body-text output of their own.
\def\IEEEphot@jvol{}\def\IEEEphot@jnum{}
\def\IEEEphot@jmonth{}\def\IEEEphot@pubyear{}
\newcommand{\jvol}[1]{\gdef\IEEEphot@jvol{#1}}
\newcommand{\jnum}[1]{\gdef\IEEEphot@jnum{#1}}
\newcommand{\jmonth}[1]{\gdef\IEEEphot@jmonth{#1}}
\newcommand{\pubyear}[1]{\gdef\IEEEphot@pubyear{#1}}

% --- \affil{...} ------------------------------------------------------
% The author kit declares affiliations in their own command, separate from
% \author. IEEEtran typesets whatever is in \@author beneath the title, so
% appending there puts the affiliation exactly where the journal shows it
% (under the author names, in smaller type) without needing \maketitle to
% be reimplemented.
\newcommand{\affil}[1]{%
  \g@addto@macro\@author{\\[2pt]\normalfont\footnotesize #1}}

% --- \doiinfo{...} ----------------------------------------------------
% The DOI / ISSN / copyright line the journal prints at the foot of the
% first page. IEEEtran's \IEEEpubid is the semantically matching command,
% but it reserves its space by requiring \IEEEpubidadjcol in the second
% column -- which this journal's sample never calls, so the mark lands on
% top of the body text (confirmed directly: the DOI line overprinted the
% first paragraph of column two). Emitting it as an unmarked first-page
% footnote puts it in the same place the journal prints it, alongside the
% receivedinfo block, with the column space properly accounted for.
\def\IEEEphot@doiinfo{}
\newcommand{\doiinfo}[1]{\gdef\IEEEphot@doiinfo{#1}}
\let\IEEEphot@origmaketitle\maketitle
\renewcommand{\maketitle}{%
  \IEEEphot@origmaketitle
  \ifx\IEEEphot@doiinfo\@empty\else
    \begingroup
      \renewcommand{\thefootnote}{}%
      \footnotetext{\footnotesize\IEEEphot@doiinfo}%
    \endgroup
  \fi}

% --- receivedinfo -----------------------------------------------------
% The "Manuscript received ... / funding" block, which the journal sets as
% an unmarked footnote on the first page. \footnotetext with an emptied
% marker reproduces that placement; the content is used verbatim.
\newsavebox{\IEEEphot@recbox}
\newenvironment{receivedinfo}
  {\begin{lrbox}{\IEEEphot@recbox}%
   \begin{minipage}{\columnwidth}\footnotesize}
  {\end{minipage}\end{lrbox}%
   \begingroup
     \renewcommand{\thefootnote}{}%
     \footnotetext{\usebox{\IEEEphot@recbox}}%
   \endgroup}

\makeatother

\endinput
