"""Equation Agent — Converts extracted equation text into LaTeX math syntax."""

import logging

logger = logging.getLogger(__name__)

class EquationAgent:
    @staticmethod
    def process_equation(equation: dict) -> str:
        """Process a structured equation into a LaTeX equation block.
        
        Args:
            equation: dict with 'id', 'latex', and optionally 'page'.
        """
        import unicodedata
        import re
        
        latex_text = equation.get("latex", "").strip()
        if not latex_text:
            return ""
            
        # Normalize Unicode alphanumeric characters (e.g., 𝑋 -> X, 𝑡 -> t)
        latex_text = unicodedata.normalize('NFKC', latex_text)
        # Convert common Unicode math symbols to LaTeX equivalents
        unicode_map = {
            '∈': '\\in', '∉': '\\notin',
            '∑': '\\sum', '∏': '\\prod',
            '∫': '\\int', '∞': '\\infty',
            '×': '\\times', '÷': '\\div',
            '≤': '\\leq', '≥': '\\geq',
            '≠': '\\neq', '≈': '\\approx',
            '±': '\\pm', '∓': '\\mp',
            'α': '\\alpha', 'β': '\\beta', 'γ': '\\gamma',
            'δ': '\\delta', 'ε': '\\epsilon', 'θ': '\\theta',
            'λ': '\\lambda', 'μ': '\\mu', 'σ': '\\sigma',
            'π': '\\pi', 'ω': '\\omega', 'φ': '\\phi',
            '−': '-', '–': '--', '—': '---',
            'ˆ': '\\hat{}',
            '←': '\\leftarrow', '→': '\\rightarrow',
            '↑': '\\uparrow', '↓': '\\downarrow',
        }
        for char, replacement in unicode_map.items():
            latex_text = latex_text.replace(char, f" {replacement} ")
            
        # Extract equation number if present, e.g. "(1)" or "[1]" at the end
        eq_number = None
        match = re.search(r'[\(\[](\d+[a-zA-Z]?)[\)\]]\s*$', latex_text)
        if match:
            eq_number = match.group(1)
            latex_text = latex_text[:match.start()].strip()
        
        # Remove blank lines to prevent LaTeX from interpreting them as \par inside math mode
        latex_text = "\n".join([line for line in latex_text.split("\n") if line.strip()])

        # If, after stripping the trailing number, nothing recognizable is left
        # (e.g. the equation was rendered as an image/custom math font and PDF
        # text extraction only picked up its citation-style number), skip it
        # rather than emitting an empty numbered box with no visible content.
        if not re.search(r'[A-Za-z0-9]', latex_text):
            return ""

        # If it's already wrapped in an equation environment, return as is
        if "\\begin{equation}" in latex_text or "\\[" in latex_text:
            return latex_text
            
        latex_lines = []
        latex_lines.append("\\begin{equation}")
        latex_lines.append("\\resizebox{\\columnwidth}{!}{$ \\displaystyle")
        latex_lines.append(latex_text)
        latex_lines.append("$}")
        if eq_number:
            latex_lines.append(f"\\tag{{{eq_number}}}")
        latex_lines.append(f"\\label{{eq:{equation.get('id', '1')}}}")
        latex_lines.append("\\end{equation}")
        
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(equations: list[dict]) -> str:
        """Process multiple equations."""
        if not equations:
            return ""
        blocks = [b for b in (EquationAgent.process_equation(e) for e in equations) if b]
        return "\n\n".join(blocks)

equation_agent = EquationAgent()
