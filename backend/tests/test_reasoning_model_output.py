"""Reasoning models (deepseek-r1) wrap their LaTeX in explanation.

The strings below are verbatim deepseek-r1:1.5b answers from a real Revista
CUCEI run. They reached the PREAMBLE unfiltered, where prose is fatal and the
stray '}' closing the explanation unbalanced it -- reported as
"1 unclosed '{' (first opened at line 30: '\\chead[C]{')".
"""

from app.ai.template_agents import (
    _AUTHOR_TOPLEVEL,
    _TITLE_TOPLEVEL,
    _braces_balanced,
    _extract_preamble_commands,
    _is_preamble_safe,
    _math_delims_balanced,
)
from app.api.v1.latex import _sanitize_final_latex
from app.latex.compiler import LatexCompiler
from app.services.template_filler import fill_template

R1_TITLE = (
    "The LaTeX code formatted according to the specified rules is:\n\n"
    "\\title{\\textbf{GIS}-Based Urban Traffic Simulation by \\textbf{Mesa} Framework}\n"
    "This ensures only the exact content of the title is included within the `\\title` environment."
)
R1_AUTHORS = (
    "\\author{Priyanshu Tiwari \\\\ Thrisha V. S \\\\ Himanshu Tiwari \\\\ Rishabh Raj}\n"
    "For the affiliations:\n"
    "- Affiliation 1: `techarena955@gmail.com`\n"
    "- Affiliation 2: `thrisha_cs@sirmvit.edu`"
)


def test_real_r1_title_reduces_to_the_command():
    out = _extract_preamble_commands(R1_TITLE, _TITLE_TOPLEVEL)
    assert out == "\\title{\\textbf{GIS}-Based Urban Traffic Simulation by \\textbf{Mesa} Framework}"
    assert _braces_balanced(out) and _is_preamble_safe(out)


def test_real_r1_authors_reduce_to_the_command():
    out = _extract_preamble_commands(R1_AUTHORS, _AUTHOR_TOPLEVEL)
    assert out.startswith("\\author{Priyanshu Tiwari")
    assert "affiliations" not in out and "techarena955" not in out
    assert _braces_balanced(out) and _is_preamble_safe(out)


def test_prose_embedded_latex_is_not_promoted_to_the_preamble():
    """A formatting command inside the chatter must not become a top-level
    command -- \\textbf in a preamble typesets and kills the run."""
    out = _extract_preamble_commands("\\title{A}\nI used \\textbf{bold}. See `\\title`.", _TITLE_TOPLEVEL)
    assert out == "\\title{A}"


def test_multi_author_acmart_block_survives_extraction():
    block = "Sure!\n\\author{A}\n\\affiliation{%\n  \\institution{X}\n  \\country{Y}}\n\\author{B}\nDone."
    out = _extract_preamble_commands(block, _AUTHOR_TOPLEVEL)
    assert out.count("\\author{") == 2
    assert "\\institution{X}" in out and "Sure" not in out and "Done" not in out


def test_unclosed_argument_is_kept_so_validation_rejects_it():
    assert not _braces_balanced(_extract_preamble_commands("\\title{A Study", _TITLE_TOPLEVEL))


def test_unpaired_display_math_is_detected():
    """The deepseek-r1 methods section: $$ opened, never closed."""
    assert _math_delims_balanced("a $$x$$ and $y$, costs \\$5 % $ in a comment")
    assert not _math_delims_balanced("$$\nL_e\n$$\ntext\n$$\nN X\nmore")


REVISTA_LIKE = r"""\documentclass[11pt]{article}
\usepackage{fancyhdr}
\pagestyle{fancy}
\chead[C]{
      \begin{tabular}{ll}
      a &
         \tiny{ \vspace{3.5mm} Licenciatura\\%Para usar en otras carreras
          Ciclo escolar: 2021A\\ %Elija el ciclo
          }\tabularnewline
          \end{tabular}%
    }
\begin{document}
\section{Intro}
Body text.
\end{document}
"""


def test_chatty_title_cannot_unbalance_a_grouped_preamble():
    """Belt and braces: even if chatter reached fill_template, the sanitised
    preamble must stay balanced and free of prose."""
    out = _sanitize_final_latex(fill_template(
        classified={
            "title": R1_TITLE, "authors": R1_AUTHORS,
            "sections": [{"type": "introduction", "content": "Body. " * 20},
                         {"type": "references", "content": "[1] A. Author, Ref, 2024."}],
            "tables": [], "figures": [], "equations": [],
        },
        template_type="ieee", image_filenames=[], custom_template_code=REVISTA_LIKE,
    ))
    assert LatexCompiler._preamble_brace_fault(out) is None
    pre = out[:out.index("\\begin{document}")]
    live = [l for l in pre.split("\n") if l.strip() and not l.lstrip().startswith("%")]
    assert not any(l.lstrip().startswith(("This ensures", "For the", "- Affiliation")) for l in live)


def test_line_break_then_comment_is_not_an_escaped_percent():
    r"""\\% is a line break followed by a comment; braces after it don't count."""
    src = "\\documentclass{article}\n\\x{a\\\\%comment {\n}\n\\begin{document}\n\\end{document}"
    assert LatexCompiler._preamble_brace_fault(src) is None


def test_body_structure_rejects_what_deepseek_r1_produced():
    """Each of these was fatal at compile time and cost the whole document its
    AI formatting at the gate; now only the offending section falls back."""
    from app.ai.template_agents import _body_structure_safe as ok
    assert not ok("Text \\item orphaned")                           # Lonely \item
    assert not ok("\\begin{block}{T}x\\end{block}")                  # beamer-only
    assert not ok("\\begin{title cmd}x\\end{title cmd}")             # invented
    assert not ok("\\begin{itemize}\\item a\\end{itemize} \\item b")  # item after list
    # Ordinary structure must still pass.
    assert ok("Prose with $x$ and \\textbf{bold}.")
    assert ok("\\begin{itemize}\\item a\\begin{enumerate}\\item b\\end{enumerate}\\item c\\end{itemize}")
    assert ok("\\begin{equation}x = 1\\end{equation}")


R1_AUTHOR_TABLE = (
    "\\author[Priyanshu Tiwari 1 , Thrisha V. S 1 , Himanshu Tiwari 2 , Rishabh Raj 1 ] {\n"
    "    \\textit{Priyanshu Tiwari} & Sir M. Visvesvaraya Institute of Technology 1 \\\\\n"
    "    \\textit{Himanshu Tiwari} & 2 , \\textit{\\nomails1337@gmail.com} \\\\\n"
    "}"
)


def test_balanced_but_uncompilable_author_block_is_rejected():
    """Real deepseek-r1 output on Revista: every other check passed it."""
    from app.ai.template_agents import _author_block_sane as ok
    assert _braces_balanced(R1_AUTHOR_TABLE) and _is_preamble_safe(R1_AUTHOR_TABLE)
    assert not ok(R1_AUTHOR_TABLE)
    # Legitimate class-specific shapes must survive.
    assert ok("\\author{A}\n\\affiliation{%\n  \\institution{X}\n  \\country{Y}}\n\\email{a@b.c}")
    assert ok("\\author[1]{A. Author}\n\\affiliation[1]{organization={Uni}}")
    assert ok("\\author{\\IEEEauthorblockN{A}\\IEEEauthorblockA{\\textit{Dept}}}")
    assert ok("\\author{\\begin{tabular}{c}A & B\\end{tabular}}")
    assert ok("\\author{Smith \\& Co}")
