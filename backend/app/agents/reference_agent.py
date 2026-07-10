"""Reference Agent — Converts raw bibliography text into LaTeX \\bibitem entries."""

import logging
import re

logger = logging.getLogger(__name__)

class ReferenceAgent:
    @staticmethod
    def process_references(references_text: str) -> str:
        """Process a raw bibliography string into LaTeX \\bibitem entries."""
        if not references_text.strip():
            return ""

        # Pre-process: sometimes OCR squashes everything into one line.
        # To avoid splitting on DOIs (10.1109) or decimals (1.5), we require a space.
        # We only match [1] or 1. (followed by space).
        text = re.sub(
            r'(?<!^)(?<!\n)\s*(\[\d{1,3}\]|\b\d{1,3}\.\s+(?=[A-Z]))', 
            r'\n\1', 
            references_text.strip()
        )
        
        lines = text.split("\n")
        items = []
        current_ref = []
        ref_count = 0

        for line in lines:
            stripped = line.strip()
            if not stripped:
                # If we hit an empty line and have a current reference, save it
                if current_ref:
                    ref_count += 1
                    ref_text = " ".join(current_ref)
                    items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")
                    current_ref = []
                continue

            # Check if this line starts a new reference entry
            # Matches: "[1]", "[1] ", "1. " (must have space to avoid DOI false positives)
            if re.match(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s+", stripped):
                # Save the previous reference if we have one
                if current_ref:
                    ref_count += 1
                    ref_text = " ".join(current_ref)
                    items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")
                
                # Strip the numbering marker from the beginning
                cleaned = re.sub(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s+", "", stripped)
                current_ref = [cleaned]
            else:
                # Continuation of the current reference
                current_ref.append(stripped)

        # Catch the last reference
        if current_ref:
            ref_count += 1
            ref_text = " ".join(current_ref)
            items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")

        # If we failed to find any numbered items but there's text,
        # just wrap the whole thing in one bibitem so it doesn't break LaTeX.
        if not items and references_text.strip():
            items.append(f"\\bibitem{{ref1}} {references_text.strip()}")

        return "\n".join(items)

reference_agent = ReferenceAgent()
