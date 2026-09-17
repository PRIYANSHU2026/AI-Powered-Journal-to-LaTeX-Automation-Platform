"""Citation and BibTeX reference generation."""

import re
import logging

logger = logging.getLogger(__name__)

# Matches an existing \cite{ref1} / \cite{ref1,ref2} command already in a
# document's body -- used by restyle_existing_citations, the counterpart
# to format_intext_citations for a document that's ALREADY been generated
# (so it starts from real \cite{} commands rather than [N] bracket
# markers). Deliberately doesn't try to match \citep{}/\citet{}/other
# natbib/biblatex forms -- no template in this codebase emits those (see
# citation_generator.format_intext_citations's docstring).
_CITE_RE = re.compile(r'\\cite\{([^}]*)\}')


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

    def csl_authors_to_string(self, authors: list[dict]) -> str:
        """CSL-JSON author list (e.g. [{"family": "Zebra", "given": "A."}])
        -> a BibTeX-style author field ("Zebra, A. and Adams, B."), the
        format BibTeX/biblatex expect in order to parse individual names
        back out correctly. Shared by structured_ref_to_bibtex (via
        format_bibtex_entry) and Reference row persistence, so both draw
        from the exact same author-string shape.
        """
        parts = []
        for a in authors:
            family = (a.get("family") or "").strip()
            given = (a.get("given") or "").strip()
            if family and given:
                parts.append(f"{family}, {given}")
            elif family or given:
                parts.append(family or given)
        return " and ".join(parts)

    def csl_year(self, structured: dict) -> str:
        """CSL-JSON's issued.date-parts (e.g. {"date-parts": [[2020, 3]]})
        -> just the year, as a string ("2020"), or "" if absent/malformed.
        Shared by structured_ref_to_bibtex and Reference row persistence.
        """
        date_parts = ((structured.get("issued") or {}).get("date-parts")) or [[]]
        return str(date_parts[0][0]) if date_parts and date_parts[0] else ""

    def structured_ref_to_bibtex(self, ref_id: str, structured: dict) -> str:
        """A CSL-JSON dict (see reference_agent.extract_structured_reference
        / crossref_lookup.lookup_doi) -> a real, standalone BibTeX entry,
        via format_bibtex_entry. Uses ref_id itself (e.g. "ref3") as the
        BibTeX key -- collision-free by construction, and directly
        traceable to the compiled document's own \\bibitem{ref3}/
        \\cite{ref3}, rather than a human-readable key
        (generate_bibtex_key's "smith2024" form) that could collide
        across entries.
        """
        entry_type = "inproceedings" if structured.get("type") == "paper-conference" else "article"

        return self.format_bibtex_entry(
            entry_type=entry_type,
            key=ref_id,
            title=structured.get("title", ""),
            author=self.csl_authors_to_string(structured.get("author") or []),
            journal=structured.get("container-title", ""),
            year=self.csl_year(structured),
            doi=structured.get("DOI", ""),
        )

    def get_bibliography_style(self, journal_type: str) -> str:
        """Get the bibliography style for a journal type."""
        return BIBLIOGRAPHY_STYLES.get(journal_type, "plain")

    def _parse_marker_numbers(self, raw: str, num_references: int) -> list[int] | None:
        """Parse a "[1]"/"[1,2]"/"[1-3]" marker's inner text into a list of
        1-indexed reference numbers, or None if it's malformed or any
        number falls outside 1..num_references -- callers must leave the
        original marker untouched in that case rather than guess: inventing
        a reference to a \\bibitem that doesn't exist trades one broken-
        reference problem (a bare "[3]" as plain text) for a worse one (an
        undefined-reference LaTeX compile error). Shared by
        linkify_citations and format_intext_citations.
        """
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
                return None  # malformed range
            elif part.isdigit():
                numbers.append(int(part))
            else:
                return None  # not purely numeric

        if not numbers or any(n < 1 or n > num_references for n in numbers):
            return None  # out of range

        return numbers

    def linkify_citations(self, body_text: str, num_references: int) -> str:
        """Replace numbered inline citation markers ([1], [1,2], [1-3]) with
        real \\cite{refN} cross-references to the \\bibitem{refN} keys
        reference_agent.process_references assigns — 1-indexed, in the
        original reference list's extraction order, which is exactly what
        a numbered marker like "[3]" in body text is referring to.

        Always produces \\cite{refN} regardless of citation style — correct
        for numeric styles, where LaTeX's own \\bibitem numbering renders
        the right bracket number automatically. For a non-numeric
        (author-date) style, use format_intext_citations instead, which
        delegates back to this method when the style IS numeric and only
        diverges when it isn't.
        """
        if num_references <= 0 or not body_text:
            return body_text

        def repl(match):
            numbers = self._parse_marker_numbers(match.group(1), num_references)
            if numbers is None:
                return match.group(0)  # leave untouched -- malformed or out of range
            keys = ",".join(f"ref{n}" for n in numbers)
            return f"\\cite{{{keys}}}"

        return re.sub(r"\[(\d+(?:\s*[,\-]\s*\d+)*)\]", repl, body_text)

    def format_intext_citations(self, body_text: str, num_references: int, styled) -> str:
        """Style-aware counterpart to linkify_citations. `styled` is a
        csl_formatter.StyledReferences (or None, meaning "no citeproc
        result available -- behave exactly like today").

        Numeric styles (styled is None, or styled.is_numeric): identical
        to linkify_citations -- \\cite{refN}, unchanged, since LaTeX's own
        \\bibitem numbering already renders the right bracket number.

        Non-numeric styles (APA, Chicago-author-date, ...): each marker is
        replaced with citeproc's own rendered in-text text (e.g.
        "(Smith, 2020)") directly, with NO \\cite{} wrapper -- \\cite{} is
        structurally incapable of author-date output here, since no
        template in this codebase loads natbib/biblatex. Markers are
        rendered left-to-right via re.sub's own scan order, which is
        document reading order -- required for correct ibid/subsequent-
        citation state in csl_formatter.render_intext_citation (its
        rendering is stateful across sequential calls). Malformed/out-of-
        range markers are left untouched, exactly like linkify_citations.

        A ref_id that citeproc never actually registered is ALSO left
        untouched, not sent to render_intext_citation -- this happens
        whenever a reference couldn't be confidently structured (e.g. an
        "et al." author list -- see extract_structured_reference) and its
        BIBLIOGRAPHY entry fell back to raw text instead. Attempting to
        render an in-text citation for a ref citeproc has no data for
        produces a garbled "(?ref1?)" placeholder, not a graceful
        fallback -- directly observed. Every ref_id present in the
        bibliography IS in styled.bibliography (see
        csl_formatter.format_references_full), so that's the correct,
        already-available membership check.
        """
        if styled is None or styled.is_numeric:
            return self.linkify_citations(body_text, num_references)

        if num_references <= 0 or not body_text:
            return body_text

        from app.services import csl_formatter

        def repl(match):
            numbers = self._parse_marker_numbers(match.group(1), num_references)
            if numbers is None:
                return match.group(0)  # leave untouched -- malformed or out of range
            ref_ids = [f"ref{n}" for n in numbers]
            if any(rid not in styled.bibliography for rid in ref_ids):
                return match.group(0)  # leave untouched -- citeproc has no data for this ref
            return csl_formatter.render_intext_citation(styled, ref_ids)

        return re.sub(r"\[(\d+(?:\s*[,\-]\s*\d+)*)\]", repl, body_text)

    def restyle_existing_citations(self, body_text: str, styled) -> str:
        """Counterpart to format_intext_citations for a document that's
        ALREADY been generated: converts existing \\cite{ref1}/
        \\cite{ref1,ref2} commands (not [N] bracket markers -- those don't
        exist anymore once a document has \\cite{} in it) to match a
        (possibly new) citation style. Used by reference_agent.
        restyle_document_citations to give an already-generated document
        the same full treatment fresh generation gets.

        Numeric style (styled.is_numeric, or styled is None): returns
        body_text completely unchanged -- \\cite{refN} already renders
        the correct bracket number natively via LaTeX's own \\bibitem
        numbering, regardless of \\bibitem's physical position in the
        list, so there is nothing to convert.

        Non-numeric: each \\cite{key1,key2,...} is replaced with
        citeproc's own rendered in-text text (e.g. "(Smith, 2020)"),
        processed left-to-right via re.sub's own scan order (document
        reading order, required for correct ibid/subsequent-citation
        state in csl_formatter.render_intext_citation). A \\cite{} whose
        key(s) citeproc has no data for -- e.g. hand-added by the user
        referencing something outside the current bibliography, or a
        reference that couldn't be confidently structured (see
        format_intext_citations's docstring for the identical situation
        at fresh-generation time) -- is left completely untouched rather
        than guessed at.
        """
        if styled is None or styled.is_numeric or not body_text:
            return body_text

        from app.services import csl_formatter

        def repl(match):
            ref_ids = [k.strip() for k in match.group(1).split(",") if k.strip()]
            if not ref_ids or any(rid not in styled.bibliography for rid in ref_ids):
                return match.group(0)  # leave untouched -- empty, or citeproc has no data for this ref
            return csl_formatter.render_intext_citation(styled, ref_ids)

        return _CITE_RE.sub(repl, body_text)

    def restyle_body_for_style(self, body_text: str, num_references: int, styled) -> str:
        """Convert a document body to match `styled` regardless of which
        marker shape it currently has: EITHER already-existing
        \\cite{...} commands (a document previously generated by this
        pipeline -- see restyle_existing_citations) OR raw [N]/[N,M]
        bracket markers still untouched (a document generated before
        this feature existed, or whose body was saved before its
        citations were ever converted at all -- see
        format_intext_citations, which is otherwise only used at fresh
        generation time). Directly observed a real document stuck in
        the second case: restyle_existing_citations alone found zero
        \\cite{} to convert and silently left every [N] marker
        untouched, even though the bibliography itself reordered fine
        (that part doesn't depend on the body at all).

        A real document has one shape or the other, essentially never a
        genuine mix, so running both passes unconditionally is safe --
        whichever pattern isn't present simply has nothing to match.
        """
        body_text = self.restyle_existing_citations(body_text, styled)
        body_text = self.format_intext_citations(body_text, num_references, styled)
        return body_text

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
