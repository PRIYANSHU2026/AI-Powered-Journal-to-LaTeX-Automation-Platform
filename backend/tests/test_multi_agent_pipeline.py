"""Tests for the Multi-Agent Pipeline components:
- Template AST parsing
- Constraint Engine
- Compliance Checker (deterministic)
- Document Assembler
"""

import pytest
from app.services.template_ast import TemplateAST, NodeType
from app.services.document_assembler import assemble_document, fill_ast_from_classified
from app.ai.constraint_engine import ConstraintEngine, GLOBAL_FORBIDDEN_ACTIONS
from app.ai.compliance_checker import ComplianceChecker, ComplianceResult


# ====================================================================
# Template AST Tests
# ====================================================================

class TestTemplateASTPlaceholder:
    """Test AST parsing of placeholder-based templates ({{TITLE}}, {{BODY}}, ...)."""

    SIMPLE_TEMPLATE = r"""\documentclass[conference]{IEEEtran}
\usepackage{graphicx}
\begin{document}
\title{{{TITLE}}}
\author{{{AUTHORS}}}
\begin{abstract}
{{ABSTRACT}}
\end{abstract}
{{BODY}}
\begin{thebibliography}{00}
{{REFERENCES}}
\end{thebibliography}
\end{document}
"""

    def test_parse_finds_all_fillable_nodes(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        fillable = ast.fillable_types()
        assert NodeType.TITLE in fillable
        assert NodeType.AUTHOR in fillable
        assert NodeType.ABSTRACT in fillable
        assert NodeType.BODY in fillable
        assert NodeType.REFERENCES in fillable

    def test_parse_docclass(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        assert ast.documentclass == "IEEEtran"

    def test_parse_packages(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        assert "graphicx" in ast.preamble_packages

    def test_fill_and_assemble(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        ast.fill("TITLE", "My Great Paper")
        ast.fill("ABSTRACT", "This paper proposes...")
        ast.fill("BODY", "\\section{Introduction}\nHello world.")
        ast.fill("REFERENCES", "\\bibitem{ref1} Author, Title, 2024.")
        result = ast.assemble()

        assert "My Great Paper" in result
        assert "This paper proposes..." in result
        assert "\\section{Introduction}" in result
        assert "\\bibitem{ref1}" in result
        # Structural commands should be preserved
        assert "\\documentclass[conference]{IEEEtran}" in result
        assert "\\usepackage{graphicx}" in result
        assert "\\begin{document}" in result
        assert "\\end{document}" in result

    def test_locked_nodes_not_modified(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        locked_count = sum(1 for n in ast.nodes if n.node_type == NodeType.LOCKED)
        assert locked_count > 0

    def test_fill_nonexistent_type_logs_warning(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        # This should not crash, just log a warning
        ast.fill("acknowledgements", "Thanks to...")

    def test_get_node(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        node = ast.get_node("title")
        assert node is not None
        assert node.node_type == NodeType.TITLE

    def test_unfilled_produces_empty_content(self):
        ast = TemplateAST.parse(self.SIMPLE_TEMPLATE, "ieee")
        result = ast.assemble()
        # Placeholders should not appear in output — they become empty strings
        assert "{{TITLE}}" not in result
        assert "{{BODY}}" not in result


class TestTemplateASTContent:
    """Test AST parsing of content-based templates (Elsevier-style)."""

    ELSEVIER_TEMPLATE = r"""\documentclass[preprint,12pt]{elsarticle}
\usepackage{graphicx}
\begin{document}
\begin{frontmatter}
\title{Paper Title}
\author[inst1]{First Author}
\begin{abstract}
Your abstract text goes here.
\end{abstract}
\begin{keyword}
keyword1 \sep keyword2
\end{keyword}
\end{frontmatter}
\section{Introduction}
\label{sec:introduction}
Your introduction text goes here.
\section{Conclusion}
\label{sec:conclusion}
Conclusion text goes here.
\bibliographystyle{elsarticle-num}
\bibliography{references}
\end{document}
"""

    def test_parse_finds_title(self):
        ast = TemplateAST.parse(self.ELSEVIER_TEMPLATE, "elsevier")
        node = ast.get_node(NodeType.TITLE)
        assert node is not None
        assert "Paper Title" in node.content

    def test_parse_finds_abstract(self):
        ast = TemplateAST.parse(self.ELSEVIER_TEMPLATE, "elsevier")
        node = ast.get_node(NodeType.ABSTRACT)
        assert node is not None
        assert "abstract text" in node.content

    def test_parse_finds_body(self):
        ast = TemplateAST.parse(self.ELSEVIER_TEMPLATE, "elsevier")
        node = ast.get_node(NodeType.BODY)
        assert node is not None
        assert "Introduction" in node.content

    def test_parse_docclass(self):
        ast = TemplateAST.parse(self.ELSEVIER_TEMPLATE, "elsevier")
        assert ast.documentclass == "elsarticle"

    def test_fill_title_preserves_wrapper(self):
        ast = TemplateAST.parse(self.ELSEVIER_TEMPLATE, "elsevier")
        ast.fill(NodeType.TITLE, "New Title")
        result = ast.assemble()
        assert "New Title" in result
        assert "\\title" in result  # wrapper should remain


# ====================================================================
# Constraint Engine Tests
# ====================================================================

class TestConstraintEngine:
    """Test constraint generation from Knowledge Graph."""

    def test_global_forbidden_actions_exist(self):
        assert len(GLOBAL_FORBIDDEN_ACTIONS) > 10

    def test_abstract_checklist(self):
        engine = ConstraintEngine({}, "ieee")
        checklist = engine.get_checklist("abstract")
        assert len(checklist) > 5
        # Should contain key abstract constraints
        assert any("citation" in item.lower() for item in checklist)
        assert any("equation" in item.lower() for item in checklist)

    def test_abstract_forbidden(self):
        engine = ConstraintEngine({}, "ieee")
        forbidden = engine.get_forbidden_actions("abstract")
        # Should include global + abstract-specific
        assert len(forbidden) > len(GLOBAL_FORBIDDEN_ACTIONS)

    def test_ieee_author_commands(self):
        kg = {"publisher": "IEEE"}
        engine = ConstraintEngine(kg, "ieee")
        constraints = engine.get_constraints("author")
        assert any("IEEEauthorblockN" in cmd for cmd in constraints.required_commands)

    def test_springer_author_commands(self):
        kg = {"publisher": "Springer"}
        engine = ConstraintEngine(kg, "springer")
        constraints = engine.get_constraints("author")
        assert any("fnm" in cmd for cmd in constraints.required_commands)

    def test_elsevier_author_commands(self):
        kg = {"publisher": "Elsevier"}
        engine = ConstraintEngine(kg, "elsevier")
        constraints = engine.get_constraints("author")
        assert any("ead" in cmd for cmd in constraints.required_commands)

    def test_format_for_prompt(self):
        engine = ConstraintEngine({}, "ieee")
        prompt = engine.format_for_prompt("abstract")
        assert "CHECKLIST:" in prompt
        assert "FORBIDDEN ACTIONS:" in prompt
        assert "✓" in prompt
        assert "✗" in prompt

    def test_body_section_constraints(self):
        engine = ConstraintEngine({}, "ieee")
        constraints = engine.get_constraints("introduction")
        assert constraints.section_type == "introduction"
        assert len(constraints.checklist) > 3
        assert any("verbatim" in item.lower() or "100%" in item for item in constraints.checklist)

    def test_keywords_elsevier_sep(self):
        kg = {"publisher": "Elsevier"}
        engine = ConstraintEngine(kg, "elsevier")
        checklist = engine.get_checklist("keywords")
        assert any("\\sep" in item for item in checklist)

    def test_llm_rules_injected(self):
        kg = {
            "llm_extracted_rules": {
                "abstract_rules": "Must be under 200 words",
            }
        }
        engine = ConstraintEngine(kg, "ieee")
        constraints = engine.get_constraints("abstract")
        assert "200 words" in constraints.notes


# ====================================================================
# Compliance Checker Tests (deterministic only, no LLM)
# ====================================================================

class TestComplianceCheckerDeterministic:
    """Test the deterministic fallback of the Compliance Checker."""

    def _make_checker(self, template_type="ieee"):
        engine = ConstraintEngine({}, template_type)
        # Pass None as provider — triggers deterministic fallback
        return ComplianceChecker(None, engine)

    def test_clean_section_passes(self):
        checker = self._make_checker()
        result = checker._deterministic_check(
            "introduction",
            r"This paper introduces a novel approach to solving the problem.",
        )
        assert result.passed
        assert result.score >= 95

    def test_documentclass_fails(self):
        checker = self._make_checker()
        result = checker._deterministic_check(
            "introduction",
            r"\documentclass{article}\begin{document}Hello\end{document}",
        )
        assert not result.passed
        assert result.score < 95
        assert any("documentclass" in v.lower() for v in result.violations)

    def test_markdown_fences_fail(self):
        checker = self._make_checker()
        result = checker._deterministic_check(
            "introduction",
            "```latex\n\\section{Intro}\nHello\n```",
        )
        assert any("markdown" in v.lower() for v in result.violations)

    def test_unicode_bullets_fail(self):
        checker = self._make_checker()
        result = checker._deterministic_check(
            "introduction",
            "The key points are:\n• Point one\n• Point two\n• Point three",
        )
        assert any("unicode" in v.lower() or "bullet" in v.lower() for v in result.violations)

    def test_abstract_with_citation_fails(self):
        checker = self._make_checker()
        result = checker._deterministic_check(
            "abstract",
            r"This paper builds on prior work \cite{smith2020}.",
        )
        assert any("citation" in v.lower() for v in result.violations)

    def test_abstract_with_equation_fails(self):
        checker = self._make_checker()
        result = checker._deterministic_check(
            "abstract",
            r"We prove that $x=1$ using \begin{equation} x^2 = 1 \end{equation}.",
        )
        assert any("equation" in v.lower() for v in result.violations)

    def test_parse_json_response(self):
        checker = self._make_checker()
        result = checker._parse_response(
            "introduction",
            '{"score": 92, "violations": ["Missing label"], "summary": "Minor issue"}',
        )
        assert result.score == 92
        assert result.violations == ["Missing label"]

    def test_parse_malformed_response(self):
        checker = self._make_checker()
        result = checker._parse_response(
            "introduction",
            "This is not JSON at all",
        )
        # Should not crash, should return a default
        assert isinstance(result, ComplianceResult)


# ====================================================================
# Document Assembler Tests
# ====================================================================

class TestDocumentAssembler:
    """Test document assembly from filled AST."""

    IEEE_TEMPLATE = r"""\documentclass[conference]{IEEEtran}
\usepackage{graphicx}
\begin{document}
\title{{{TITLE}}}
\author{{{AUTHORS}}}
\begin{abstract}
{{ABSTRACT}}
\end{abstract}
{{BODY}}
\begin{thebibliography}{00}
{{REFERENCES}}
\end{thebibliography}
\end{document}
"""

    def test_assemble_produces_valid_document(self):
        ast = TemplateAST.parse(self.IEEE_TEMPLATE, "ieee")
        ast.fill("TITLE", "Test Paper")
        ast.fill("AUTHORS", "\\IEEEauthorblockN{John Doe}")
        ast.fill("ABSTRACT", "This is the abstract.")
        ast.fill("BODY", "\\section{Introduction}\nHello world.")
        ast.fill("REFERENCES", "\\bibitem{ref1} Author, Title, 2024.")

        result = assemble_document(ast)

        assert "\\documentclass[conference]{IEEEtran}" in result
        assert "Test Paper" in result
        assert "John Doe" in result
        assert "This is the abstract." in result
        assert "\\section{Introduction}" in result
        assert "\\bibitem{ref1}" in result
        assert "\\begin{document}" in result
        assert "\\end{document}" in result

    def test_empty_refs_stripped(self):
        ast = TemplateAST.parse(self.IEEE_TEMPLATE, "ieee")
        ast.fill("TITLE", "Test")
        # Don't fill references — should result in empty bibliography stripped
        result = assemble_document(ast)
        # The empty bibliography should be removed
        assert "\\begin{thebibliography}{00}\n\n\\end{thebibliography}" not in result

    def test_no_duplicate_begin_document(self):
        template = r"""\documentclass{article}
\begin{document}
\title{{{TITLE}}}
{{BODY}}
\end{document}
"""
        ast = TemplateAST.parse(template, "article")
        ast.fill("TITLE", "Test")
        ast.fill("BODY", "\\begin{document}\nDuplicate!\n\\end{document}")
        result = assemble_document(ast)
        assert result.count("\\begin{document}") == 1
        assert result.count("\\end{document}") == 1
