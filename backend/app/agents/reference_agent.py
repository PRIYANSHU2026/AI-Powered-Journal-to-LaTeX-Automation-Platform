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
        # We look for markers like [1], 1., or 1) and insert newlines before them.
        # This handles cases like "... 2)T. LIU ET AL." where there's no space.
        text = re.sub(
            r'(?<!^)(?<!\n)\s*(\[\d{1,3}\]|\b\d{1,3}\.\s?|(?<!\()\b\d{1,3}\)\s?)', 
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
            # Matches: "[1]", "1. ", "1)"
            if re.match(r"^\[\d{1,3}\]|^\d{1,3}\.\s|^\d{1,3}\)", stripped):
                # Save the previous reference if we have one
                if current_ref:
                    ref_count += 1
                    ref_text = " ".join(current_ref)
                    items.append(f"\\bibitem{{ref{ref_count}}} {ref_text}")
                
                # Strip the numbering marker from the beginning
                cleaned = re.sub(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s*|^\d{1,3}\)\s*", "", stripped)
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
