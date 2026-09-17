"""Regression coverage for the "File ended while scanning use of \\next"
class of failure: an orphaned comment.sty-managed environment (CCSXML,
acks, comment, printonly, screenonly, anonsuppress) whose \\end{} was lost
somewhere upstream must never be "repaired" by relocating a synthetic
closer -- that swallows the rest of the document into a verbatim scan and
produces exactly this crash. It must instead be deleted, payload included.
"""

import re

import pytest

from app.api.v1.latex import _sanitize_final_latex
from app.services.template_filler import (
    _names_in_single_author_macro,
    _parse_authors_generic,
    _parse_authors_standard,
)

ACM_TEMPLATE = r"""\documentclass[sigconf]{acmart}
\begin{document}
\title{Sample}
\author{Ben Trovato}
\affiliation{\institution{Somewhere}\country{Ireland}}
\begin{abstract}
Original abstract.
\end{abstract}

\begin{CCSXML}
<ccs2012>
 <concept>
  <concept_id>10010520.10010553.10010562</concept_id>
  <concept_desc>Computer systems organization~Embedded systems</concept_desc>
 </concept>
</ccs2012>
\end{CCSXML}

\ccsdesc[500]{Computer systems organization~Embedded systems}
\keywords{a, b}
\maketitle
\section{Introduction}
Body.
\section{Conclusion}
Done.
\begin{acks}
Thanks to everyone.
\end{acks}
\begin{thebibliography}{1}
\bibitem{r1} A. Author, Ref, 2024.
\end{thebibliography}
\end{document}
"""


@pytest.mark.parametrize("env", ["CCSXML", "acks", "comment", "printonly", "screenonly", "anonsuppress"])
def test_orphaned_comment_env_is_deleted_not_relocated(env):
    """An orphaned \\begin{env} must be removed -- along with its payload --
    never "fixed" by moving a closer to just before \\end{document}, which
    would make comment.sty scan the entire rest of the paper as one verbatim
    block and die trying to find a marker that no longer exists nearby."""
    doc = (
        "\\documentclass{article}\n\\begin{document}\n"
        f"\\begin{{{env}}}\n"
        "payload_with_a_bare_underscore_like_concept_id_here\n\n"
        "\\section{Introduction}\nReal content.\n"
        "\\section{Conclusion}\nDone.\n"
        "\\end{document}\n"
    )
    out = _sanitize_final_latex(doc)
    assert out.count(f"\\begin{{{env}}}") == 0
    assert out.count(f"\\end{{{env}}}") == 0
    # The unsafe payload must not survive as unescaped visible text.
    assert "payload_with_a_bare_underscore" not in out
    # Everything structurally AFTER the orphaned block must be untouched.
    assert "Introduction" in out
    assert "Conclusion" in out
    assert out.count(r"\end{document}") == 1


def test_orphaned_ccsxml_in_real_acm_template_stays_compilable_shape():
    """The exact real-world shape: acmart's own CCSXML sample, with its
    \\end{CCSXML} lost upstream (simulating whatever defect stranded it)."""
    broken = ACM_TEMPLATE.replace(r"\end{CCSXML}", "")
    out = _sanitize_final_latex(broken)
    assert out.count(r"\begin{CCSXML}") == 0
    assert out.count(r"\end{CCSXML}") == 0
    assert "concept_id" not in out  # raw XML payload must not leak as text
    assert r"\maketitle" in out
    assert "Introduction" in out
    assert r"\begin{thebibliography}" in out
    assert out.count(r"\end{document}") == 1


def test_normal_environments_still_get_synthetic_closer():
    """Non-comment.sty environments (a normal \\begin{table} etc.) should
    keep the existing, safe auto-close-before-\\end{document} repair --
    only the verbatim-scanned ones are exempted."""
    doc = (
        "\\documentclass{article}\n\\begin{document}\n"
        "\\begin{table}\nA & B \\\\\n"
        "\\section{Introduction}\nReal content.\n"
        "\\end{document}\n"
    )
    out = _sanitize_final_latex(doc)
    assert out.count(r"\begin{table}") == 1
    assert out.count(r"\end{table}") == 1
    assert "Real content." in out


def test_custom_template_excludecomment_is_detected():
    """A template can register its OWN comment-type environment via
    comment.sty's \\excludecomment -- not just acmart's known names."""
    doc = (
        "\\documentclass{article}\n"
        "\\usepackage{comment}\n"
        "\\excludecomment{reviewernotes}\n"
        "\\begin{document}\n"
        "\\begin{reviewernotes}\nsome_internal_note_text\n\n"
        "\\section{Introduction}\nReal content.\n"
        "\\end{document}\n"
    )
    out = _sanitize_final_latex(doc)
    assert out.count(r"\begin{reviewernotes}") == 0
    assert "some_internal_note" not in out
    assert "Introduction" in out


# ---- ACM one-author-per-macro (the acmart comma/several-authors warning) ----

def test_crammed_author_macro_is_split_generic():
    raw = r"\author{A One \\ B Two \\ C Three}"
    out = _parse_authors_generic(raw)
    assert out.count(r"\author{") == 3
    assert "A One" in out and "B Two" in out and "C Three" in out


def test_crammed_author_macro_is_split_standard():
    """_parse_authors_standard is the one actually used for ACM/Elsevier/Nature."""
    raw = r"\author{A One \and B Two \and C Three}"
    out = _parse_authors_standard(raw)
    assert out.count(r"\author{") == 3


def test_single_author_is_never_split():
    out = _parse_authors_generic(r"\author{Ben Trovato}")
    assert out == r"\author{Ben Trovato}"


def test_lastname_comma_firstname_is_not_misread_as_a_list():
    """A single "Lastname, Firstname" author must survive as ONE \\author{},
    not be shredded into two garbage entries on the comma."""
    out = _parse_authors_generic(r"\author{Smith, John}")
    assert out.count(r"\author{") == 1
    assert "Smith, John" in out


def test_names_in_single_author_macro_detector():
    assert len(_names_in_single_author_macro(r"\author{A \\ B \\ C}")) == 3
    assert _names_in_single_author_macro(r"\author{Ben Trovato}") is None
    assert _names_in_single_author_macro(r"\author{Smith, John}") is None
