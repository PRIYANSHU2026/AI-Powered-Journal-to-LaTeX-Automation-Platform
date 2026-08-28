"""Tests for shared heading detection + section-hierarchy logic.

Covers the fix for hierarchy loss: a custom, non-whitelisted subsection like
"5.7 Tools and Technologies" -> "5.7.1 Programming Language" must be detected
as a heading, nested at the right level, inherit its semantic category from
its nearest ancestor, and never have its original heading text rewritten.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.models.document_ir import DocumentIR, SectionElement
from app.services import heading_hierarchy as hh
from app.services.template_filler import fill_template


# ---------------------------------------------------------------------------
# build_section_hierarchy
# ---------------------------------------------------------------------------

def _ir_with_sections(sections):
    ir = DocumentIR()
    ir.sections = sections
    return ir


def test_hierarchy_levels_and_parent_ids():
    ir = _ir_with_sections([
        SectionElement(id="s1", heading="5 Methodology", numbering="5", section_type="methodology", order=0),
        SectionElement(id="s2", heading="5.7 Tools and Technologies", numbering="5.7", section_type=None, order=1),
        SectionElement(id="s3", heading="5.7.1 Programming Language", numbering="5.7.1", section_type=None, order=2),
        SectionElement(id="s4", heading="5.7.2 Data Manipulation", numbering="5.7.2", section_type=None, order=3),
        SectionElement(id="s5", heading="6 Results", numbering="6", section_type="results", order=4),
    ])
    ir = hh.build_section_hierarchy(ir)

    levels = [s.level for s in ir.sections]
    assert levels == [1, 2, 3, 3, 1]

    by_id = {s.id: s for s in ir.sections}
    assert by_id["s2"].parent_id == "s1"
    assert by_id["s3"].parent_id == "s2"
    assert by_id["s4"].parent_id == "s2"
    assert by_id["s5"].parent_id is None


def test_hierarchy_category_inheritance_preserves_heading_text():
    ir = _ir_with_sections([
        SectionElement(id="s1", heading="5 Methodology", numbering="5", section_type="methodology", order=0),
        SectionElement(id="s2", heading="5.7 Tools and Technologies", numbering="5.7", section_type=None, order=1),
        SectionElement(id="s3", heading="5.7.1 Programming Language", numbering="5.7.1", section_type=None, order=2),
    ])
    ir = hh.build_section_hierarchy(ir)
    by_id = {s.id: s for s in ir.sections}

    # Category is inherited from the nearest ancestor that has one...
    assert by_id["s2"].section_type == "methodology"
    assert by_id["s2"].category_source == "inherited"
    assert by_id["s3"].section_type == "methodology"

    # ...but the original heading text is never rewritten.
    assert by_id["s2"].heading == "5.7 Tools and Technologies"
    assert by_id["s3"].heading == "5.7.1 Programming Language"


def test_hierarchy_uncategorized_when_no_ancestor_has_a_category():
    ir = _ir_with_sections([
        SectionElement(id="s1", heading="9.1 Something Genuinely Novel", numbering="9.1", section_type=None, order=0),
    ])
    ir = hh.build_section_hierarchy(ir)
    assert ir.sections[0].section_type == "uncategorized"
    assert ir.sections[0].category_source == "uncategorized"
    assert ir.sections[0].category_confidence == 0.0


# ---------------------------------------------------------------------------
# looks_like_generic_heading
# ---------------------------------------------------------------------------

def test_generic_heading_multi_level_numbering_accepted():
    assert hh.looks_like_generic_heading("5.7 Tools and Technologies") is True
    assert hh.looks_like_generic_heading("5.7.1 Programming Language") is True


def test_generic_heading_unnumbered_bold_or_caps_accepted():
    assert hh.looks_like_generic_heading("Tools and Technologies", is_bold=True) is True
    assert hh.looks_like_generic_heading("TOOLS AND TECHNOLOGIES") is True


def test_generic_heading_rejects_numbered_prose():
    text = "3 patients were excluded due to missing data."
    assert hh.looks_like_generic_heading(text) is False


def test_generic_heading_rejects_plain_prose():
    text = "The proposed method achieves higher accuracy than baseline models."
    assert hh.looks_like_generic_heading(text) is False


# ---------------------------------------------------------------------------
# resolve_unknown_categories (Phase 2 — Ollama classification, fail-open)
# ---------------------------------------------------------------------------

class _FakeOllamaOK:
    async def is_available(self):
        return True

    async def generate(self, prompt=None, system_prompt=None, temperature=0.1, max_tokens=200, model_name=None):
        return json.dumps({"category": "methodology", "confidence": 0.9})


class _FakeOllamaGarbage:
    async def is_available(self):
        return True

    async def generate(self, **kwargs):
        return "not json at all"


class _FakeOllamaUnavailable:
    async def is_available(self):
        return False

    async def generate(self, **kwargs):
        raise AssertionError("generate() must not be called when Ollama is unavailable")


async def test_resolve_unknown_categories_classifies_via_llm(monkeypatch):
    monkeypatch.setattr("app.ai.ollama_provider.OllamaProvider", _FakeOllamaOK)
    ir = _ir_with_sections([
        SectionElement(id="s1", heading="9.1 Something Genuinely Novel", numbering="9.1", section_type=None, order=0),
    ])
    ir = hh.build_section_hierarchy(ir)
    assert ir.sections[0].category_source == "uncategorized"

    ir = await hh.resolve_unknown_categories(ir)
    assert ir.sections[0].section_type == "methodology"
    assert ir.sections[0].category_source == "llm"
    assert ir.sections[0].category_confidence == 0.9


async def test_resolve_unknown_categories_fails_open_on_bad_json(monkeypatch):
    monkeypatch.setattr("app.ai.ollama_provider.OllamaProvider", _FakeOllamaGarbage)
    ir = _ir_with_sections([
        SectionElement(id="s1", heading="9.1 Something Genuinely Novel", numbering="9.1", section_type=None, order=0),
    ])
    ir = hh.build_section_hierarchy(ir)

    ir = await hh.resolve_unknown_categories(ir)
    assert ir.sections[0].section_type == "uncategorized"
    assert ir.sections[0].category_source == "uncategorized"


async def test_resolve_unknown_categories_noop_when_ollama_unavailable(monkeypatch):
    monkeypatch.setattr("app.ai.ollama_provider.OllamaProvider", _FakeOllamaUnavailable)
    ir = _ir_with_sections([
        SectionElement(id="s1", heading="9.1 Something Genuinely Novel", numbering="9.1", section_type=None, order=0),
    ])
    ir = hh.build_section_hierarchy(ir)

    ir = await hh.resolve_unknown_categories(ir)
    assert ir.sections[0].section_type == "uncategorized"


# ---------------------------------------------------------------------------
# template_filler: level-aware rendering + no heading renaming
# ---------------------------------------------------------------------------

def test_build_body_sections_preserves_heading_and_nests_levels():
    classified = {
        "title": "Test Paper",
        "authors": "Jane Doe",
        "sections": [
            {"id": "s0", "type": "literature_review", "heading": "Prior Work", "content": "Some related work.", "level": 1, "page_range": []},
            {"id": "s1", "type": "methodology", "heading": "5 Methodology", "content": "Intro to methodology.", "level": 1, "page_range": []},
            {"id": "s2", "type": "methodology", "heading": "5.7 Tools and Technologies", "content": "We used various tools.", "level": 2, "page_range": []},
            {"id": "s3", "type": "methodology", "heading": "5.7.1 Programming Language", "content": "Python was used.", "level": 3, "page_range": []},
        ],
        "author_elements": [],
    }
    latex = fill_template(classified, template_type="ieee")

    # The original heading text must survive verbatim...
    assert "Prior Work" in latex
    # ...and never get silently renamed to the canonical display name.
    assert "Related Work" not in latex

    assert r"\section{5 Methodology}" in latex
    assert r"\subsection{5.7 Tools and Technologies}" in latex
    assert r"\subsubsection{5.7.1 Programming Language}" in latex


def test_build_body_sections_escapes_special_characters_in_heading():
    # A raw heading containing LaTeX-special characters (#, &) must be
    # escaped before being embedded in \section{}/\subsection{} — otherwise
    # it breaks the sectioning macro's argument parsing (LaTeX's classic
    # "Illegal parameter number in definition of \@svsechd" failure).
    classified = {
        "title": "Test Paper",
        "authors": "Jane Doe",
        "sections": [
            {"id": "s0", "type": "methodology", "heading": "C# Programming", "content": "Some content.", "level": 1, "page_range": []},
            {"id": "s1", "type": "methodology", "heading": "Data & Analysis", "content": "More content.", "level": 2, "page_range": []},
        ],
        "author_elements": [],
    }
    latex = fill_template(classified, template_type="ieee")

    assert r"\section{C\# Programming}" in latex
    assert r"\subsection{Data \& Analysis}" in latex
    # Raw, unescaped special characters must never reach a sectioning macro.
    assert "\\section{C# Programming}" not in latex
    assert "\\subsection{Data & Analysis}" not in latex


def test_ai_formatted_content_is_not_re_escaped_but_braces_are_balanced():
    # ai_formatted content (from the Ollama per-section LaTeX reconstruction
    # step) must be trusted as-is — not run through the plain-text escaper,
    # which would mangle \\, &, ~, and \textbf{...} into garbage — but a
    # truncated/malformed command (e.g. cut off by the model's token limit)
    # must still not be able to abort the whole compilation with a fatal
    # "File ended while scanning use of \textbf" error.
    classified = {
        "title": "Test Paper",
        "authors": "Jane Doe",
        "sections": [
            {
                "id": "s1", "type": "methodology", "heading": "3.2 Gradient Computation",
                "level": 1, "page_range": [],
                "ai_formatted": True,
                "content": (
                    r"\begin{align*}" "\n"
                    r"\textbf{Gradient} &= \nabla_{w_1, w_2} f(x) \\" "\n"
                    r"\end{align*}" "\n"
                    r"Bold text \textbf{cut off by a token limit"
                ),
            },
        ],
        "author_elements": [],
    }
    latex = fill_template(classified, template_type="ieee")

    # Genuine LaTeX syntax survives untouched.
    assert r"\begin{align*}" in latex
    assert r"\nabla_{w_1, w_2} f(x) \\" in latex
    assert "\\textbackslash{}" not in latex

    # The truncated command got its closing brace restored.
    assert r"\textbf{cut off by a token limit}" in latex


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
