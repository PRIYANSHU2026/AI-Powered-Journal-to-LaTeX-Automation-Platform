"""Tests for the LaTeX Pre-Compilation Validator."""

import os
import sys
import tempfile

# Ensure backend app is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.latex.validator import LatexValidator, ValidationResult


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _run_validator(content: str, work_dir: str | None = None, kg: dict | None = None) -> ValidationResult:
    v = LatexValidator(work_dir=work_dir, template_kg=kg)
    return v.validate_and_fix(content)


# ---------------------------------------------------------------------------
# Unicode tests
# ---------------------------------------------------------------------------

def test_unicode_bullets():
    content = r"\section{Intro}" "\nHere is a bullet • and a dash — and an em dash –."
    result = _run_validator(content)
    assert "•" not in result.fixed_content
    assert "—" not in result.fixed_content
    assert "–" not in result.fixed_content
    assert r"\textbullet{}" in result.fixed_content
    assert "---" in result.fixed_content


def test_unicode_greek():
    content = r"\section{Intro}" "\nThe value of α is approximately 0.05, and μ = 3.14."
    result = _run_validator(content)
    assert "α" not in result.fixed_content
    assert "μ" not in result.fixed_content
    assert r"$\alpha$" in result.fixed_content
    assert r"$\mu$" in result.fixed_content


def test_unicode_math_operators():
    content = r"\section{Intro}" "\nWe have x ≤ y and a ≠ b, with error ± 0.01."
    result = _run_validator(content)
    assert "≤" not in result.fixed_content
    assert "≠" not in result.fixed_content
    assert "±" not in result.fixed_content


def test_unicode_unknown_char():
    content = r"\section{Intro}" "\nUnknown char: \u2603"  # Snowman
    result = _run_validator(content)
    assert "\u2603" not in result.fixed_content
    assert "?" in result.fixed_content


# ---------------------------------------------------------------------------
# Reserved character tests
# ---------------------------------------------------------------------------

def test_raw_ampersand_in_text():
    content = r"""\documentclass{article}
\begin{document}
Smith \& Jones published results. Also R&D is important.
\end{document}"""
    result = _run_validator(content)
    # The existing \& should remain, the raw & should be escaped
    assert r"R\&D" in result.fixed_content


def test_ampersand_inside_tabular_preserved():
    content = r"""\documentclass{article}
\begin{document}
\begin{tabular}{ll}
A & B \\
C & D \\
\end{tabular}
\end{document}"""
    result = _run_validator(content)
    # & inside tabular should NOT be escaped
    assert "A & B" in result.fixed_content or r"A \& B" not in result.fixed_content


def test_hash_in_text():
    content = r"""\documentclass{article}
\begin{document}
This is item #1 in our list.
\end{document}"""
    result = _run_validator(content)
    assert r"\#" in result.fixed_content


# ---------------------------------------------------------------------------
# Bibliography tests
# ---------------------------------------------------------------------------

def test_natbib_cite_conflict():
    content = r"""\documentclass{article}
\usepackage{natbib}
\usepackage{cite}
\begin{document}
Hello world.
\end{document}"""
    result = _run_validator(content)
    assert r"\usepackage{cite}" not in result.fixed_content
    assert r"\usepackage{natbib}" in result.fixed_content


def test_empty_thebibliography():
    content = r"""\documentclass{article}
\begin{document}
Hello.
\begin{thebibliography}{10}
\end{thebibliography}
\end{document}"""
    result = _run_validator(content)
    assert r"\begin{thebibliography}" not in result.fixed_content


def test_thebibliography_no_bibitem():
    content = r"""\documentclass{article}
\begin{document}
Hello.
\begin{thebibliography}{10}
Some random text without bibitem.
\end{thebibliography}
\end{document}"""
    result = _run_validator(content)
    assert r"\begin{thebibliography}" not in result.fixed_content


# ---------------------------------------------------------------------------
# Image tests
# ---------------------------------------------------------------------------

def test_image_zero_width():
    content = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
\includegraphics[width=0]{fig1.png}
\end{document}"""
    result = _run_validator(content)
    assert "width=0]" not in result.fixed_content or "width=0.8" in result.fixed_content


def test_missing_image_warning():
    with tempfile.TemporaryDirectory() as tmpdir:
        content = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
\includegraphics{nonexistent.png}
\end{document}"""
        result = _run_validator(content, work_dir=tmpdir)
        warnings = [i for i in result.issues if i.category == "image"]
        assert len(warnings) > 0


# ---------------------------------------------------------------------------
# Figure tests
# ---------------------------------------------------------------------------

def test_figure_missing_caption():
    content = r"""\documentclass{article}
\begin{document}
\begin{figure}[h]
\includegraphics{fig1.png}
\label{fig:one}
\end{figure}
\end{document}"""
    result = _run_validator(content)
    warnings = [i for i in result.issues if i.category == "figure" and "caption" in i.message.lower()]
    assert len(warnings) > 0


def test_figure_missing_label():
    content = r"""\documentclass{article}
\begin{document}
\begin{figure}[h]
\includegraphics{fig1.png}
\caption{My figure}
\end{figure}
\end{document}"""
    result = _run_validator(content)
    warnings = [i for i in result.issues if i.category == "figure" and "label" in i.message.lower()]
    assert len(warnings) > 0


# ---------------------------------------------------------------------------
# Equation tests
# ---------------------------------------------------------------------------

def test_mismatched_equation_env():
    content = r"""\documentclass{article}
\begin{document}
\begin{equation}
x = y
\end{document}"""
    result = _run_validator(content)
    assert r"\end{equation}" in result.fixed_content


# ---------------------------------------------------------------------------
# Environment mismatch tests
# ---------------------------------------------------------------------------

def test_missing_end_env():
    content = r"""\documentclass{article}
\begin{document}
\begin{itemize}
\item One
\item Two
\end{document}"""
    result = _run_validator(content)
    assert r"\end{itemize}" in result.fixed_content


def test_extra_end_env():
    content = r"""\documentclass{article}
\begin{document}
Hello.
\end{center}
\end{document}"""
    result = _run_validator(content)
    # The excess \end{center} should be removed
    assert content.count(r"\end{center}") > result.fixed_content.count(r"\end{center}")


# ---------------------------------------------------------------------------
# Author block tests
# ---------------------------------------------------------------------------

def test_tabular_in_author():
    content = r"""\documentclass[conference]{IEEEtran}
\author{
\begin{tabular}{c}
John Doe \\
MIT
\end{tabular}
}
\begin{document}
\maketitle
\end{document}"""
    result = _run_validator(content)
    assert r"\begin{tabular}" not in result.fixed_content


# ---------------------------------------------------------------------------
# Reference validation tests
# ---------------------------------------------------------------------------

def test_duplicate_bibitem():
    content = r"""\documentclass{article}
\begin{document}
\cite{smith2020}
\begin{thebibliography}{10}
\bibitem{smith2020} Smith, 2020.
\bibitem{smith2020} Smith, 2020 duplicate.
\end{thebibliography}
\end{document}"""
    result = _run_validator(content)
    dup_issues = [i for i in result.issues if i.category == "references" and "Duplicate" in i.message]
    assert len(dup_issues) > 0


def test_undefined_citation():
    content = r"""\documentclass{article}
\begin{document}
\cite{jones2021}
\begin{thebibliography}{10}
\bibitem{smith2020} Smith, 2020.
\end{thebibliography}
\end{document}"""
    result = _run_validator(content)
    undef_issues = [i for i in result.issues if i.category == "references" and "not in bibliography" in i.message]
    assert len(undef_issues) > 0


# ---------------------------------------------------------------------------
# Run all
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
