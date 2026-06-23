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
        latex_text = equation.get("latex", "").strip()
        if not latex_text:
            return ""
            
        # Clean up some common OCR issues with math
        latex_text = latex_text.replace("∑", "\\sum").replace("∏", "\\prod")
        latex_text = latex_text.replace("∫", "\\int").replace("∞", "\\infty")
        latex_text = latex_text.replace("×", "\\times").replace("÷", "\\div")
        
        # Remove blank lines to prevent LaTeX from interpreting them as \par inside math mode
        latex_text = "\n".join([line for line in latex_text.split("\n") if line.strip()])
        
        # If it's already wrapped in an equation environment, return as is
        if "\\begin{equation}" in latex_text or "\\[" in latex_text:
            return latex_text
            
        latex_lines = []
        latex_lines.append("\\begin{equation}")
        latex_lines.append(latex_text)
        latex_lines.append(f"\\label{{eq:{equation.get('id', '1')}}}")
        latex_lines.append("\\end{equation}")
        
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(equations: list[dict]) -> str:
        """Process multiple equations."""
        if not equations:
            return ""
        return "\n\n".join([EquationAgent.process_equation(e) for e in equations])

equation_agent = EquationAgent()
