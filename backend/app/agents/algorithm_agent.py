"""Algorithm Agent — Formats extracted code or pseudocode into LaTeX algorithm blocks."""

import logging

logger = logging.getLogger(__name__)

class AlgorithmAgent:
    @staticmethod
    def process_code(code_text: str, is_pseudocode: bool = True) -> str:
        """Process code text into LaTeX algorithmic or listings block."""
        if not code_text.strip():
            return ""
            
        lines = code_text.split('\n')
        
        if is_pseudocode:
            # Wrap in algorithmic block
            latex_lines = [
                "\\begin{algorithm}",
                "\\caption{Algorithm}",
                "\\begin{algorithmic}[1]"
            ]
            
            for line in lines:
                cleaned = line.strip()
                if not cleaned:
                    continue
                # Simple heuristic mapping for pseudocode keywords
                lower_line = cleaned.lower()
                if lower_line.startswith("if "):
                    latex_lines.append(f"\\IF{{{cleaned[3:]}}}")
                elif lower_line.startswith("else if "):
                    latex_lines.append(f"\\ELSIF{{{cleaned[8:]}}}")
                elif lower_line == "else" or lower_line == "else:":
                    latex_lines.append("\\ELSE")
                elif lower_line.startswith("end if") or lower_line == "endif":
                    latex_lines.append("\\ENDIF")
                elif lower_line.startswith("for "):
                    latex_lines.append(f"\\FOR{{{cleaned[4:]}}}")
                elif lower_line.startswith("end for") or lower_line == "endfor":
                    latex_lines.append("\\ENDFOR")
                elif lower_line.startswith("while "):
                    latex_lines.append(f"\\WHILE{{{cleaned[6:]}}}")
                elif lower_line.startswith("end while") or lower_line == "endwhile":
                    latex_lines.append("\\ENDWHILE")
                elif lower_line.startswith("return "):
                    latex_lines.append(f"\\RETURN {cleaned[7:]}")
                else:
                    latex_lines.append(f"\\STATE {cleaned}")
                    
            latex_lines.append("\\end{algorithmic}")
            latex_lines.append("\\end{algorithm}")
            
        else:
            # Wrap in standard code listing
            latex_lines = [
                "\\begin{lstlisting}[language=Python, caption={Code Snippet}]"
            ]
            latex_lines.extend(lines)
            latex_lines.append("\\end{lstlisting}")
            
        return "\n".join(latex_lines)

    @staticmethod
    def process_all(code_blocks: list[dict]) -> str:
        if not code_blocks:
            return ""
        return "\n\n".join([AlgorithmAgent.process_code(c.get("text", "")) for c in code_blocks])

algorithm_agent = AlgorithmAgent()
