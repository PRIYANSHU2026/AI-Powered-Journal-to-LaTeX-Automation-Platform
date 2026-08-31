"""Citation and BibTeX reference generation."""

import re
import logging

logger = logging.getLogger(__name__)


# Bibliography style mapping per journal
BIBLIOGRAPHY_STYLES = {
    "ieee": "IEEEtran",
    "acm": "ACM-Reference-Format",
    "springer": "spbasic",
    "elsevier": "elsarticle-num",
    "nature": "naturemag",
    "apa": "apalike",
}


class CitationGenerator:
    """Generates BibTeX entries and manages citations."""

    def parse_reference_text(self, text: str) -> list[str]:
        """Split a references section into individual reference entries."""
        # Pattern 1: Numbered references [1], [2], etc.
        numbered = re.split(r"\n\s*\[\d+\]\s*", text)
        if len(numbered) > 1:
            return [ref.strip() for ref in numbered if ref.strip()]

        # Pattern 2: Author-year references
        refs = re.split(r"\n(?=[A-Z][a-z]+,?\s+[A-Z])", text)
        if len(refs) > 1:
            return [ref.strip() for ref in refs if ref.strip()]

        # Pattern 3: Line-separated
        refs = [line.strip() for line in text.split("\n") if line.strip() and len(line.strip()) > 20]
        return refs

    def generate_bibtex_key(self, author: str, year: str) -> str:
        """Generate a BibTeX citation key from author and year."""
        if not author:
            return f"ref{year}"
        # Extract first author's last name
        last_name = author.split(",")[0].strip().split()[-1].lower()
        # Remove special characters
        last_name = re.sub(r"[^a-z]", "", last_name)
        return f"{last_name}{year}"

    def format_bibtex_entry(
        self,
        entry_type: str = "article",
        key: str = "ref2024",
        title: str = "",
        author: str = "",
        journal: str = "",
        year: str = "",
        volume: str = "",
        number: str = "",
        pages: str = "",
        doi: str = "",
        publisher: str = "",
        booktitle: str = "",
    ) -> str:
        """Format a complete BibTeX entry."""
        fields = []
        if title:
            fields.append(f"  title = {{{title}}}")
        if author:
            fields.append(f"  author = {{{author}}}")
        if journal and entry_type == "article":
            fields.append(f"  journal = {{{journal}}}")
        if booktitle and entry_type == "inproceedings":
            fields.append(f"  booktitle = {{{booktitle}}}")
        if year:
            fields.append(f"  year = {{{year}}}")
        if volume:
            fields.append(f"  volume = {{{volume}}}")
        if number:
            fields.append(f"  number = {{{number}}}")
        if pages:
            fields.append(f"  pages = {{{pages}}}")
        if doi:
            fields.append(f"  doi = {{{doi}}}")
        if publisher:
            fields.append(f"  publisher = {{{publisher}}}")

        return f"@{entry_type}{{{key},\n" + ",\n".join(fields) + "\n}"

    def get_bibliography_style(self, journal_type: str) -> str:
        """Get the bibliography style for a journal type."""
        return BIBLIOGRAPHY_STYLES.get(journal_type, "plain")

    def linkify_citations(self, body_text: str, num_references: int) -> str:
        """Replace numbered inline citation markers ([1], [1,2], [1-3]) with
        real \\cite{refN} cross-references to the \\bibitem{refN} keys
        reference_agent.process_references assigns — 1-indexed, in the
        original reference list's extraction order, which is exactly what
        a numbered marker like "[3]" in body text is referring to.

        A marker whose number(s) fall outside 1..num_references is left
        untouched rather than guessed at: inventing a \\cite to a
        \\bibitem that doesn't exist trades one broken-reference problem
        (a bare "[3]" as plain text) for a worse one (an undefined-
        reference LaTeX compile error), so this only ever converts markers
        it can map with confidence.
        """
        if num_references <= 0 or not body_text:
            return body_text

        def repl(match):
            raw = match.group(1)
            numbers = []
            for part in raw.split(","):
                part = part.strip()
                if "-" in part:
                    bounds = part.split("-")
                    if len(bounds) == 2 and bounds[0].strip().isdigit() and bounds[1].strip().isdigit():
                        start, end = int(bounds[0]), int(bounds[1])
                        if start <= end:
                            numbers.extend(range(start, end + 1))
                            continue
                    return match.group(0)  # malformed range -- leave untouched
                elif part.isdigit():
                    numbers.append(int(part))
                else:
                    return match.group(0)  # not purely numeric -- leave untouched

            if not numbers or any(n < 1 or n > num_references for n in numbers):
                return match.group(0)  # out of range -- never invent a dangling \cite

            keys = ",".join(f"ref{n}" for n in numbers)
            return f"\\cite{{{keys}}}"

        return re.sub(r"\[(\d+(?:\s*[,\-]\s*\d+)*)\]", repl, body_text)

    def detect_citation_placeholders(self, text: str) -> list[dict]:
        """Detect citation placeholders in text like [1], [2,3], (Author, 2024)."""
        placeholders = []

        # Numbered citations: [1], [1,2], [1-3]
        for match in re.finditer(r"\[(\d+(?:[,\-]\d+)*)\]", text):
            placeholders.append({
                "type": "numbered",
                "text": match.group(0),
                "numbers": match.group(1),
                "position": match.start(),
            })

        # Author-year citations: (Author, 2024), (Author et al., 2024)
        for match in re.finditer(r"\(([A-Z][a-z]+(?:\s+et\s+al\.?)?,\s*\d{4})\)", text):
            placeholders.append({
                "type": "author_year",
                "text": match.group(0),
                "content": match.group(1),
                "position": match.start(),
            })

        return placeholders


citation_generator = CitationGenerator()
