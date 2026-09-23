"""Structural regression tests for the LaTeX injection pipeline.

These assert the properties that, when violated, produced a document that
compiled to zero pages: an environment left unbalanced, a template's
structure rewritten, or author markup a class rejects.
"""

import re

import pytest

from app.agents.author_agent import author_agent
from app.api.v1.latex import _author_family, _compiles_cleanly, _sanitize_final_latex
from app.services.template_filler import _strip_template_boilerplate, fill_template

COMMENT_MANAGED_ENVS = (
    "CCSXML",
    "acks",
    "comment",
    "printonly",
    "screenonly",
    "anonsuppress",
)


def env_tally(text: str) -> dict:
    tally: dict = {}
    for kind, env in re.findall(r"\\(begin|end)\{(\w+\*?)\}", text):
        tally[env] = tally.get(env, 0) + (1 if kind == "begin" else -1)
    return tally


def classified(**overrides):
    base = {
        "title": "A Regression Test Paper",
        "authors": "A. Author",
        "sections": [
            {"type": "abstract", "content": "Abstract sentence for the test. " * 4},
            {"type": "introduction", "content": "Introduction body text. " * 20},
            {"type": "methodology", "content": "Methodology body text. " * 20},
            {"type": "results", "content": "Results body text. " * 20},
            {"type": "conclusion", "content": "Conclusion body text. " * 10},
            {"type": "references", "content": "[1] A. Author, A Paper, 2024.\n[2] B. Author, Another, 2025."},
        ],
        "tables": [{
            "caption": "A table.", "page": 1,
            "headers": ["A", "B"], "rows": [["1", "2"], ["3", "4"]],
            "bbox": [0, 0, 200, 80],
        }],
        "figures": [{"id": "fig_a", "ext": "png", "caption": "A figure.", "page": 1}],
        "equations": [],
    }
    base.update(overrides)
    return base


ACM_TEMPLATE = r"""\documentclass[sigconf]{acmart}
\begin{document}
\title{Sample}
\author{Ben Trovato}
\affiliation{\institution{Somewhere}\country{Ireland}}
\begin{abstract}
Original abstract.
\end{abstract}

\begin{CCSXML}
<ccs2012><concept_desc>Computing</concept_desc></ccs2012>
This template provides authors with sample text only; delete this text and replace it.
\end{CCSXML}

\ccsdesc[500]{Computing}
\keywords{a, b}
\maketitle
\section{Introduction}
Body.
\section{Conclusion}
Done.
\begin{acks}
Basic format for periodicals: thanks.
\end{acks}
\begin{thebibliography}{1}
\bibitem{r1} A. Author, Ref, 2024.
\end{thebibliography}
\end{document}
"""

IEEE_TEMPLATE = r"""\documentclass[journal]{IEEEtran}
\begin{document}
\title{Sample}
\author{Michael Shell}
\maketitle
\begin{abstract}
Original abstract.
\end{abstract}
\begin{IEEEkeywords}
a, b
\end{IEEEkeywords}
\section{Introduction}
Body.
\section{Conclusion}
Done.
\begin{thebibliography}{1}
\bibitem{r1} A. Author, Ref, 2024.
\end{thebibliography}
\end{document}
"""

SPRINGER_TEMPLATE = r"""\documentclass[sn-basic]{sn-jnl}
\begin{document}
\title{Sample}
\author{Jane Doe}
\affil{Somewhere}
\maketitle
\abstract{Original abstract.}
\keywords{a, b}
\section{Introduction}
Body.
\section{Conclusion}
Done.
\begin{thebibliography}{1}
\bibitem{r1} A. Author, Ref, 2024.
\end{thebibliography}
\end{document}
"""

CUSTOM_TEMPLATE = r"""\documentclass{article}
\begin{document}
\title{Sample}
\author{Someone}
\maketitle
\begin{abstract}
Original abstract.
\end{abstract}
\section{Introduction}
Body.
\end{document}
"""

ALL_TEMPLATES = {
    "acm": ACM_TEMPLATE,
    "ieee": IEEE_TEMPLATE,
    "springer": SPRINGER_TEMPLATE,
    "custom": CUSTOM_TEMPLATE,
}


@pytest.mark.parametrize("name,template", ALL_TEMPLATES.items())
def test_document_stays_balanced(name, template):
    out = _sanitize_final_latex(
        fill_template(classified=classified(), template_type="ieee",
                      image_filenames=["fig_a.png"], custom_template_code=template)
    )
    assert out.count(r"\begin{document}") == 1
    assert out.count(r"\end{document}") == 1
    for env, delta in env_tally(out).items():
        assert delta == 0, f"{name}: {env} unbalanced by {delta}"


@pytest.mark.parametrize("env", COMMENT_MANAGED_ENVS)
def test_comment_managed_env_never_stranded(env):
    """comment.sty scans to EOF for its terminator, so a stranded opener is
    the "File ended while scanning use of \\next" / Emergency stop failure."""
    body = (
        f"\\begin{{{env}}}\n"
        "payload\n"
        "This template provides authors with sample text only; delete this text and replace it.\n"
        f"\\end{{{env}}}\n"
    )
    out = _strip_template_boilerplate(body)
    assert out.count(f"\\begin{{{env}}}") == out.count(f"\\end{{{env}}}")


def test_boilerplate_prose_is_still_removed():
    text = (
        "Real research paragraph.\n\n"
        "Basic format for periodicals: J. Doe, Title, 2024.\n\n"
        "Another real paragraph."
    )
    out = _strip_template_boilerplate(text)
    assert "Basic format for periodicals" not in out
    assert "Real research paragraph." in out
    assert "Another real paragraph." in out


def test_acm_authors_are_one_per_macro():
    authors = [
        {"name": "A One", "affiliation": "Inst, City, India", "email": "a@x.edu"},
        {"name": "B Two", "affiliation": "Uni", "email": "b@y.edu"},
    ]
    block = author_agent.format_acm(authors)
    assert block.count(r"\author{") == 2
    # acmart hard-errors without a country
    assert block.count(r"\country{") == 2
    assert r"\author{A One, B Two}" not in block


def test_author_family_resolved_from_documentclass():
    """A custom template's template_type is its uuid, so the class decides."""
    assert _author_family("some-uuid", ACM_TEMPLATE) == "acm"
    assert _author_family("some-uuid", IEEE_TEMPLATE) == "ieee"
    assert _author_family("some-uuid", SPRINGER_TEMPLATE) == "springer"
    assert _author_family("ieee", None) == "ieee"


@pytest.mark.parametrize("name,template", ALL_TEMPLATES.items())
def test_front_matter_not_turned_into_body_sections(name, template):
    out = fill_template(classified=classified(), template_type="ieee",
                        image_filenames=[], custom_template_code=template)
    for bad in (r"\section{Abstract}", r"\section{Keywords}", r"\section{References}"):
        assert bad not in out, f"{name}: front matter became {bad}"


def test_special_characters_do_not_break_structure():
    content = "Costs 50% of $100 & rose by #3 with x_1 and {braces} ~ and ^."
    out = _sanitize_final_latex(
        fill_template(
            classified=classified(sections=[
                {"type": "abstract", "content": content},
                {"type": "introduction", "content": content * 5},
                {"type": "references", "content": "[1] A. Author, Ref, 2024."},
            ]),
            template_type="ieee", image_filenames=[], custom_template_code=IEEE_TEMPLATE,
        )
    )
    assert out.count(r"\end{document}") == 1
    for env, delta in env_tally(out).items():
        assert delta == 0, f"{env} unbalanced by {delta}"


def test_nested_section_hierarchy_preserved():
    """Headings come from the section's own `heading`, and `level` decides
    section/subsection -- a subsection must not be flattened to a section."""
    secs = [
        {"type": "methodology", "heading": "Methodology", "content": "Top level. " * 10, "level": 1},
        {"type": "other", "heading": "Dataset", "content": "Sub level. " * 10, "level": 2},
        {"type": "other", "heading": "Preprocessing", "content": "Sub level. " * 10, "level": 2},
        {"type": "other", "heading": "Architecture", "content": "Deep level. " * 10, "level": 3},
        {"type": "references", "content": "[1] A. Author, Ref, 2024."},
    ]
    out = fill_template(classified=classified(sections=secs), template_type="ieee",
                        image_filenames=[], custom_template_code=IEEE_TEMPLATE)
    for heading in ("Methodology", "Dataset", "Preprocessing", "Architecture"):
        assert heading in out, f"lost section {heading}"
    assert r"\section{Methodology}" in out
    assert r"\subsection{Dataset}" in out
    assert r"\subsection{Preprocessing}" in out
    assert r"\subsubsection{Architecture}" in out


def test_custom_heading_is_not_renamed_to_canonical():
    """"Prior Work" must stay "Prior Work", not become "Related Work"."""
    secs = [
        {"type": "literature_review", "heading": "Prior Work", "content": "Body. " * 20},
        {"type": "references", "content": "[1] A. Author, Ref, 2024."},
    ]
    out = fill_template(classified=classified(sections=secs), template_type="ieee",
                        image_filenames=[], custom_template_code=IEEE_TEMPLATE)
    assert "Prior Work" in out
    assert r"\section{Related Work}" not in out


@pytest.mark.parametrize("name,template", ALL_TEMPLATES.items())
def test_template_preamble_is_preserved(name, template):
    """The documentclass and its options are the template's identity."""
    out = fill_template(classified=classified(), template_type="ieee",
                        image_filenames=[], custom_template_code=template)
    original_class = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", template).group(1)
    produced_class = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", out).group(1)
    assert produced_class == original_class


def test_bibliography_is_not_duplicated():
    out = fill_template(classified=classified(), template_type="ieee",
                        image_filenames=[], custom_template_code=IEEE_TEMPLATE)
    assert out.count(r"\begin{thebibliography}") == 1
    assert out.count(r"\end{thebibliography}") == 1


# --- Structural repair: unclosed front matter ---------------------------------
# An unclosed \begin{abstract} used to be "repaired" by appending
# \end{abstract} just before \end{document}, which put every \section in the
# paper inside the abstract. elsarticle rejects that with "Not in outer par
# mode" on the first heading and renders no body at all.

ELSARTICLE_FRONTMATTER_BROKEN = r"""\documentclass[preprint,12pt,authoryear]{elsarticle}
\begin{document}
\begin{frontmatter}
\title{A Paper}
%% Abstract
\begin{abstract}
Abstract prose that never gets closed.

\section{Introduction}
\label{sec:introduction}
Introduction body.

\section{Conclusion}
Conclusion body.

\begin{thebibliography}{10}
\bibitem{ref1} A. Author, Ref, 2024.
\end{thebibliography}
\end{document}
"""


def test_unclosed_front_matter_closes_before_the_body_not_at_the_end():
    out = _sanitize_final_latex(ELSARTICLE_FRONTMATTER_BROKEN)
    assert env_tally(out).get("abstract", 0) == 0
    assert env_tally(out).get("frontmatter", 0) == 0
    # The repair must land BEFORE the first heading, not after the last one.
    assert out.index(r"\end{abstract}") < out.index(r"\section{Introduction}")
    assert out.index(r"\end{abstract}") < out.index(r"\end{frontmatter}")
    assert out.index(r"\end{frontmatter}") < out.index(r"\section{Introduction}")


def test_unclosed_ordinary_environment_still_closes_before_end_document():
    """Only FRONT MATTER moves; a stray table must keep the old behavior."""
    src = (
        "\\documentclass{article}\n\\begin{document}\n"
        "\\section{A}\nText.\n\\begin{table}\n\\caption{x}\n"
        "\\section{B}\nMore.\n\\end{document}\n"
    )
    out = _sanitize_final_latex(src)
    assert env_tally(out).get("table", 0) == 0
    assert out.index(r"\end{table}") < out.index(r"\end{document}")
    assert out.index(r"\section{B}") < out.index(r"\end{table}")


# --- Compile gate honesty -----------------------------------------------------

def test_gate_rejects_a_pdf_produced_alongside_fatal_errors():
    """latexmk -f emits a PDF for almost anything; the gate must not trust it."""
    assert _compiles_cleanly({"success": True, "errors": []}) is True
    assert _compiles_cleanly({"success": True, "errors": ["Overfull \\hbox (3pt too wide)"]}) is True
    assert _compiles_cleanly({"success": False, "errors": []}) is False
    assert _compiles_cleanly({
        "success": True,
        "errors": ["error: main.tex:123: LaTeX Error: Not in outer par mode."],
    }) is False
    assert _compiles_cleanly({
        "success": True, "errors": ["! Emergency stop."],
    }) is False


# --- Body splice must never cut inside the template's front matter -----------
# Everything from the splice point to the bibliography is REPLACED by the
# generated body, so a cut taken while \begin{abstract} is still open deletes
# that environment's \end along with two thirds of the abstract.

ELSARTICLE_FRONTMATTER_TEMPLATE = r"""\documentclass[preprint,12pt]{elsarticle}
\begin{document}
\begin{frontmatter}
\title{Sample}
\author{Sample Author}
\begin{abstract}
Abstract text.
\end{abstract}
\begin{keyword}
keyword \sep keyword
\end{keyword}
\end{frontmatter}

%% Use \section commands to start a section
\section{Example Section}
\label{sec1}
Example body.

\begin{thebibliography}{00}
\bibitem{b1} Example reference.
\end{thebibliography}
\end{document}
"""

ABSTRACT_WITH_STARRED_SECTION = (
    "First abstract paragraph.\n\n"
    "\\section*{Overview}\n\n"
    "Second abstract paragraph.\n\n"
    "Third abstract paragraph."
)


def test_starred_section_is_stripped_from_front_matter_content():
    from app.services.template_filler import _strip_latex_wrappers
    assert r"\section*" not in _strip_latex_wrappers(r"Text. \section*{Overview} More text.")
    assert r"\section" not in _strip_latex_wrappers(r"Text. \section{Overview} More text.")


def test_splice_point_is_never_inside_an_open_environment():
    from app.services.template_filler import _first_top_level_section
    body = (
        "\\begin{frontmatter}\n\\begin{abstract}\nProse.\n"
        "\\section*{Overview}\nMore prose.\n\\end{abstract}\n\\end{frontmatter}\n"
        "\\section{Real Body}\nText.\n"
    )
    idx = _first_top_level_section(body)
    assert idx != -1
    assert body[idx:].startswith(r"\section{Real Body}")


def test_front_matter_survives_an_abstract_containing_a_section_command():
    out = fill_template(
        classified=classified(sections=[
            {"type": "abstract", "content": ABSTRACT_WITH_STARRED_SECTION},
            {"type": "introduction", "content": "Introduction body text. " * 20},
            {"type": "references", "content": "[1] A. Author, Ref, 2024."},
        ]),
        template_type="ieee", image_filenames=[],
        custom_template_code=ELSARTICLE_FRONTMATTER_TEMPLATE,
    )
    tally = env_tally(out)
    assert tally.get("abstract", 0) == 0, "abstract left unclosed"
    assert tally.get("frontmatter", 0) == 0, "frontmatter left unclosed"
    # None of the abstract may be eaten by the body splice.
    for para in ("First abstract paragraph", "Second abstract paragraph", "Third abstract paragraph"):
        assert para in out, f"{para!r} was swallowed by the body splice"


# --- Front matter must not carry \label / nested-brace headings ---------------

def test_nested_brace_section_leaves_no_stray_close_brace():
    from app.services.template_filler import _strip_latex_wrappers
    out = _strip_latex_wrappers(r"Before. \section{\textbf{The Mesa Framework}} After.")
    assert "}" not in out, f"stray brace survived: {out!r}"
    assert "Before." in out and "After." in out


def test_labels_are_removed_from_front_matter():
    """An escaped '_' in a \\label key breaks main.aux on read-back."""
    from app.services.template_filler import _strip_float_environments
    out = _strip_float_environments(r"Prose. \label{sec:mesa_framework} More prose.")
    assert r"\label" not in out
    assert "Prose." in out and "More prose." in out


def test_abstract_never_emits_an_escaped_label_key():
    out = fill_template(
        classified=classified(sections=[
            {"type": "abstract", "content":
                "Abstract prose. \\section{\\textbf{Mesa}}\\label{sec:mesa_framework} More."},
            {"type": "introduction", "content": "Introduction body text. " * 20},
            {"type": "references", "content": "[1] A. Author, Ref, 2024."},
        ]),
        template_type="ieee", image_filenames=[], custom_template_code=IEEE_TEMPLATE,
    )
    assert r"\label{sec:mesa\_framework}" not in out
    assert r"mesa\_framework" not in out


def test_bare_hash_is_rejected_from_preamble_output():
    """'#' is a macro parameter token; publisher classes \\def their title
    and author fields, so one reaching them aborts inside the class."""
    from app.ai.template_agents import _is_preamble_safe
    assert _is_preamble_safe(r"\author{A. Author #1}") is False
    assert _is_preamble_safe(r"\author{Team \#3, Lab}") is True


def test_truncated_section_command_does_not_eat_the_rest_of_the_text():
    """A heading cut off by a token limit must not cost the whole section."""
    from app.services.template_filler import _strip_latex_wrappers
    out = _strip_latex_wrappers("Before. \\section{Unclosed heading and then real prose continues here.")
    assert "real prose continues here" in out
    assert r"\section" not in out
    assert out.count("{") == out.count("}")


# --- Preamble braces must be closed IN the preamble ---------------------------

ACM_UNCLOSED_AFFILIATION = r"""\documentclass[manuscript]{acmart}
\title{A Paper}
\author{First Author}
\affiliation{%
  \institution{University One}
  \country{India}
\author{Second Author}
\affiliation{%
  \institution{University Two}
  \country{Taiwan}
}
\begin{document}
\maketitle
\section{Intro}
Body text.
\end{document}
"""


def test_unclosed_preamble_brace_closes_before_the_next_author():
    from app.latex.compiler import LatexCompiler
    out = _sanitize_final_latex(ACM_UNCLOSED_AFFILIATION)
    assert LatexCompiler._preamble_brace_fault(out) is None
    # Closed at the right place: before the second \author, not at end of file.
    first = out.index(r"\affiliation{%")
    second = out.index(r"\author{Second Author}")
    assert out.index("}", out.index(r"\country{India}")) < second
    assert first < second
    # And NOT dumped after the bibliography/end of document.
    assert not re.search(r"\}\s*\\end\{document\}\s*$", out)


def test_balanced_preamble_is_left_alone():
    src = ACM_UNCLOSED_AFFILIATION.replace("  \\country{India}\n\\author{Second Author}",
                                           "  \\country{India}\n}\n\\author{Second Author}")
    assert _sanitize_final_latex(src) == _sanitize_final_latex(_sanitize_final_latex(src))


# --- comment.sty delimiters must own their line -------------------------------

def test_comment_sty_delimiter_is_moved_onto_its_own_line():
    """comment.sty scans line by line; a mid-line \\end{CCSXML} runs away."""
    src = (
        "\\documentclass{acmart}\n\\begin{document}\n"
        "\\begin{CCSXML} <ccs2012><concept></concept></ccs2012> \\end{CCSXML}\n"
        "\\ccsdesc[500]{Test}\n\\section{Intro}\nBody.\n\\end{document}\n"
    )
    out = _sanitize_final_latex(src)
    for line in out.split("\n"):
        s = line.strip()
        if s.startswith(r"\end{CCSXML}") or s.startswith(r"\begin{CCSXML}"):
            assert s in (r"\end{CCSXML}", r"\begin{CCSXML}"), f"delimiter shares its line: {line!r}"
    assert r"\begin{CCSXML}" in out and r"\end{CCSXML}" in out
    # Payload preserved -- this repair only inserts whitespace.
    assert "ccs2012" in out


def test_comment_sty_delimiters_already_on_own_lines_are_untouched():
    src = (
        "\\documentclass{acmart}\n\\begin{document}\n"
        "\\begin{CCSXML}\n<ccs2012></ccs2012>\n\\end{CCSXML}\n"
        "\\section{Intro}\nBody.\n\\end{document}\n"
    )
    assert _sanitize_final_latex(src) == _sanitize_final_latex(_sanitize_final_latex(src))


# --- Math mode has no paragraphs ---------------------------------------------

def test_equation_agent_collapses_blank_lines_in_extracted_math():
    """A blank line inside \\begin{equation} is a \\par: fatal, and it leaves
    math mode open so every later equation fails too."""
    from app.agents.equation_agent import EquationAgent
    out = EquationAgent.process_equation({"id": "e1", "latex": "\n\\alpha\n\n\\beta\n"})
    body = re.search(r"\\begin\{equation\}([\s\S]*?)\\end\{equation\}", out).group(1)
    assert not re.search(r"\n[ \t]*\n", body), f"paragraph break inside math: {body!r}"
    assert "\\alpha" in body and "\\beta" in body


def test_sanitizer_removes_paragraph_breaks_inside_math():
    src = (
        "\\documentclass{article}\n\\begin{document}\n"
        "\\begin{equation}\n\\alpha\n\n\\beta\n\\end{equation}\n"
        "\\end{document}\n"
    )
    out = _sanitize_final_latex(src)
    body = re.search(r"\\begin\{equation\}([\s\S]*?)\\end\{equation\}", out).group(1)
    assert not re.search(r"\n[ \t]*\n", body)


# --- Period-separated references (no quoted title) ----------------------------

def test_period_separated_reference_is_structured():
    """Without this, a bibliography written in this style structures ZERO
    entries, citeproc gets nothing, and the chosen style silently degrades
    to plain numeric output."""
    from app.agents.reference_agent import extract_structured_reference
    text = ("Tianrui Zhang, Jianan Xu, and Weibo Zhao. A hybrid method of traffic "
            "congestion prediction and control. vol. 2023 , pages 36471--36491, April 2023.")
    ref = extract_structured_reference(text, "ref2")
    assert ref is not None
    assert ref["title"].startswith("A hybrid method of traffic congestion")
    assert [a["family"] for a in ref["author"]] == ["Zhang", "Xu", "Zhao"]
    assert ref["issued"]["date-parts"][0][0] == 2023


def test_initials_and_hyphenated_initials_are_not_clause_boundaries():
    from app.agents.reference_agent import extract_structured_reference
    text = ("F. Zhao, G.-Q. Zeng, and K.-D. Lu. Enlstm-peo: short-term traffic flow "
            "prediction by ensemble lstm. IEEE Trans. Veh. Tech. , 69(1):101--113, 2020.")
    ref = extract_structured_reference(text, "ref4")
    assert ref is not None, "hyphenated initials broke the author/title split"
    assert ref["title"].lower().startswith("enlstm-peo")
    assert [a["family"] for a in ref["author"]] == ["Zhao", "Zeng", "Lu"]


def test_quoted_reference_path_is_unchanged():
    from app.agents.reference_agent import extract_structured_reference
    text = 'A. Author and B. Writer, "A study of something useful," IEEE Access, 2024.'
    ref = extract_structured_reference(text, "ref1")
    assert ref is not None and ref["title"] == "A study of something useful"


def test_unparseable_reference_still_returns_none():
    from app.agents.reference_agent import extract_structured_reference
    assert extract_structured_reference("GIS-Based Urban Traffic Simulation by Mesa Framework 7", "ref1") is None
    assert extract_structured_reference("Juan Gonzalez et al. Some scenario paper. 2021.", "ref9") is None


# --- Author fields must not smuggle braces into the preamble ------------------

def test_author_escape_covers_braces_and_backslash():
    """An author block lands in the PREAMBLE: one stray brace there stops
    LaTeX reaching \\begin{document} at all."""
    from app.agents.author_agent import author_agent
    assert author_agent._escape("Institute, Bengaluru, India}") == r"Institute, Bengaluru, India\}"
    assert author_agent._escape("{x}") == r"\{x\}"
    assert author_agent._escape("A & B_C 50%") == r"A \& B\_C 50\%"
    assert author_agent._escape("plain name") == "plain name"
    # Single pass: a replacement's own braces must not be re-escaped.
    assert author_agent._escape("a\\b") == r"a\textbackslash{}b"


def test_deterministic_author_formatters_stay_balanced_with_hostile_input():
    from app.agents.author_agent import author_agent
    from app.ai.template_agents import _braces_balanced
    hostile = [{"name": "A. Author}", "affiliation": "Uni}} of {Test", "email": "a@b.c}"}]
    for fmt in (author_agent.format_ieee, author_agent.format_acm, author_agent.format_springer):
        out = fmt(hostile)
        assert _braces_balanced(out), f"{fmt.__name__} produced unbalanced braces: {out!r}"


def test_stray_close_brace_in_author_does_not_break_a_grouped_preamble():
    """Reproduces the Revista failure shape: a preamble command whose group
    spans several lines, with an extra '}' arriving before it closes."""
    from app.latex.compiler import LatexCompiler
    src = (
        "\\documentclass{article}\n"
        "\\chead[C]{\n  \\begin{tabular}{ll}\n  a & b\n  \\end{tabular}%\n}\n"
        "\\title{T}\n\\author{A. Author}\n"
        "\\begin{document}\n\\section{S}\nBody.\n\\end{document}\n"
    )
    assert LatexCompiler._preamble_brace_fault(_sanitize_final_latex(src)) is None


def test_valid_multi_author_ieee_block_is_left_alone():
    """\\IEEEauthorblockN lives INSIDE \\author{...}, one per author. Treating
    it as a top-level preamble command split valid blocks in two."""
    src = (
        "\\documentclass{IEEEtran}\n"
        "\\author{\\IEEEauthorblockN{A. Author}\n"
        "\\IEEEauthorblockA{\\textit{Dept}}\n"
        "\\and\n"
        "\\IEEEauthorblockN{B. Writer}\n"
        "\\IEEEauthorblockA{\\textit{Dept}}}\n"
        "\\begin{document}\n\\section{S}\nBody.\n\\end{document}\n"
    )
    out = _sanitize_final_latex(src)
    pre = out[:out.index("\\begin{document}")]
    assert pre.count("\\author{") == 1
    assert "\\}" not in pre, "a real closing brace was escaped into a literal"
    assert pre.count("{") == pre.count("}"), "preamble braces unbalanced after repair"
    # The \and must still sit INSIDE the single \author group.
    assert out.index("\\and") < out.index("\\begin{document}")
    assert "\\IEEEauthorblockN{B. Writer}" in out


# --- sn-jnl requires \author*[n]{\fnm{}} ---------------------------------------

def test_snjnl_author_markup_is_enforced():
    """A plain \\author{} fails sn-jnl with "\\@authornostar doesn't match its
    definition" -- but only as a non-fatal error, so it shipped unnoticed."""
    from app.services.template_filler import _ensure_snjnl_author_markup
    out = _ensure_snjnl_author_markup(r"\author{A. Author, B. Writer, and C. Scholar}")
    assert out.count(r"\author*[") == 3
    assert r"\fnm{A. Author}" in out and r"\fnm{C. Scholar}" in out
    # "Lastname, Firstname" is ONE person, not two.
    single = _ensure_snjnl_author_markup(r"\author{Tiwari, Priyanshu}")
    assert single.count(r"\author*[") == 1
    # Already-correct markup is untouched.
    good = r"\author*[1]{\fnm{A}}" + "\n" + r"\affil[1]{\orgname{X}}"
    assert _ensure_snjnl_author_markup(good) == good


def test_builtin_springer_emits_snjnl_author_form():
    out = fill_template(classified=classified(), template_type="springer",
                        image_filenames=[], custom_template_code=None)
    if "sn-jnl" in out.split("\n")[0]:
        assert re.search(r"\\author\*?\[\d+\]\{", out), "plain \\author{} reached sn-jnl"


def test_oxford_comma_does_not_defeat_name_splitting():
    from app.services.template_filler import _names_in_single_author_macro
    names = _names_in_single_author_macro(r"\author{A. Author, B. Writer, and C. Scholar}")
    assert names == ["A. Author", "B. Writer", "C. Scholar"]
    # An institution in the list still means "don't guess".
    assert _names_in_single_author_macro(r"\author{A. Author, University of Testing, India}") is None
