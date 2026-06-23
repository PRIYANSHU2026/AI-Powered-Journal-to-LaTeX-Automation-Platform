"""Custom template analyzer for user-uploaded journal templates."""

import re
import logging

logger = logging.getLogger(__name__)


class TemplateAnalyzer:
    """Analyzes uploaded LaTeX template files to extract structure and formatting rules."""

    def analyze_tex_file(self, tex_content: str) -> dict:
        """Analyze a .tex template file and extract its configuration."""
        config = {
            "documentclass": self._extract_documentclass(tex_content),
            "packages": self._extract_packages(tex_content),
            "bibliography_style": self._extract_bib_style(tex_content),
            "citation_style": self._detect_citation_style(tex_content),
            "sections": self._extract_section_structure(tex_content),
            "has_abstract": "\\begin{abstract}" in tex_content,
            "has_keywords": any(
                kw in tex_content for kw in ["\\keywords", "\\begin{keyword", "IEEEkeywords"]
            ),
            "column_layout": self._detect_columns(tex_content),
            "author_format": self._extract_author_format(tex_content),
            "extra_preamble": self._extract_preamble(tex_content),
        }
        return config

    def _extract_documentclass(self, text: str) -> str:
        """Extract \\documentclass declaration."""
        match = re.search(r"\\documentclass(\[.*?\])?\{.*?\}", text)
        return match.group(0) if match else r"\documentclass{article}"

    def _extract_packages(self, text: str) -> list[str]:
        """Extract all \\usepackage declarations."""
        packages = []
        for match in re.finditer(r"\\usepackage(?:\[.*?\])?\{(.*?)\}", text):
            pkg_str = match.group(1)
            # Handle comma-separated packages
            for pkg in pkg_str.split(","):
                pkg = pkg.strip()
                if pkg:
                    packages.append(pkg)
        return packages

    def _extract_bib_style(self, text: str) -> str | None:
        """Extract \\bibliographystyle."""
        match = re.search(r"\\bibliographystyle\{(.*?)\}", text)
        return match.group(1) if match else None

    def _detect_citation_style(self, text: str) -> str:
        """Detect citation style from content."""
        if "natbib" in text:
            return "author_year"
        if "\\cite{" in text:
            return "numbered"
        return "numbered"

    def _extract_section_structure(self, text: str) -> list[str]:
        """Extract section headings from template."""
        sections = []
        for match in re.finditer(r"\\section\*?\{(.*?)\}", text):
            sections.append(match.group(1))
        return sections

    def _detect_columns(self, text: str) -> int:
        """Detect column layout."""
        if "twocolumn" in text or "IEEEtran" in text:
            return 2
        return 1

    def _extract_author_format(self, text: str) -> str | None:
        """Extract author formatting pattern."""
        match = re.search(r"\\author\{(.*?)\}", text, re.DOTALL)
        if match:
            return match.group(0)[:500]  # Limit length
        return None

    def _extract_preamble(self, text: str) -> str:
        """Extract custom preamble (between documentclass and \\begin{document})."""
        match = re.search(
            r"\\documentclass.*?\n(.*?)\\begin\{document\}",
            text,
            re.DOTALL,
        )
        if match:
            preamble = match.group(1)
            # Remove \usepackage lines (already extracted)
            lines = []
            for line in preamble.split("\n"):
                if not line.strip().startswith("\\usepackage"):
                    lines.append(line)
            return "\n".join(lines).strip()
        return ""


template_analyzer = TemplateAnalyzer()
