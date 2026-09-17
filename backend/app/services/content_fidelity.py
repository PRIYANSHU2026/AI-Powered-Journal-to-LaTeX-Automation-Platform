"""Shared content-fidelity check: does a generated LaTeX document actually
contain everything that was extracted from the source document?

Originally lived inline in the /compile endpoint's "Validation Gate" (which
uses it to warn a user that a stored, already-generated document is stale
relative to fresh extraction). The exact same signal is also needed
model-side, right after an AI pipeline freehand-writes a LaTeX document
(app.ai.pipeline.AIPipeline.generate_latex_reasoning): a reasoning model
asked to reproduce a whole paper in one completion can truncate or
paraphrase content (drop sections, skip figures, omit the bibliography
entirely, shorten the abstract) the exact same way a stale-cache mismatch
looks -- extracted content that user-visible generated LaTeX doesn't have.
Factored out so both call sites agree on what "missing content" means
instead of maintaining two copies of this logic that can drift apart.
"""

import re


def content_fidelity_errors(metadata: dict, latex_content: str) -> list[str]:
    """Compare extracted `metadata` (a project's sections_json) against
    `latex_content` (a fully generated LaTeX document) and return a list of
    human-readable descriptions of anything extracted that the document is
    missing. Empty list means the document accounts for everything.
    """
    if not metadata:
        return []

    sections = metadata.get("sections") or []
    ext_sections = len([
        s for s in sections
        if s.get("type") not in [
            "abstract", "keywords", "references", "acknowledgments",
            "author", "affiliation", "email", "orcid",
        ]
    ])
    ext_figures = len(metadata.get("figures") or [])
    ext_tables = len(metadata.get("tables") or [])
    ext_equations = len(metadata.get("equations") or [])

    ext_authors = len([s for s in sections if (s.get("type") or "").lower() == "author"])
    if ext_authors == 0 and metadata.get("authors"):
        raw_authors = str(metadata.get("authors", ""))
        names = []
        for line in raw_authors.split('\n'):
            if '@' in line and len(line) < 60:
                continue
            if re.search(r'department|university|institute|college|school of', line, re.IGNORECASE):
                continue
            cleaned = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\d,\s]+$', '', line).strip()
            cleaned = re.sub(r'^[\d¹²³⁴⁵⁶⁷⁸⁹⁰\s]+', '', cleaned).strip()
            if cleaned and len(cleaned) < 50 and not re.search(r'department|email|university', cleaned, re.IGNORECASE):
                names.append(cleaned)
        ext_authors = len(names) if names else 1

    ext_refs = 0
    ref_section = next((s for s in sections if (s.get("type") or "").lower() == "references"), None)
    if ref_section and ref_section.get("content"):
        from app.agents.reference_agent import reference_agent
        parsed_refs = reference_agent.process_references(str(ref_section.get("content", "")))
        ext_refs = len(re.findall(r'\\bibitem', parsed_refs))

    # Generated counts. Nested headings (subsection/subsubsection from the
    # section-hierarchy pass) are legitimate content, not missing content.
    gen_sections = len(re.findall(r'\\(?:sub)*section\*?\{', latex_content))
    gen_figures = len(re.findall(r'\\begin\{figure\*?\}', latex_content))
    gen_tables = len(re.findall(r'\\begin\{table\*?\}', latex_content))
    # An extracted "equation" whose content doesn't actually look like math
    # (equation_agent.py's defensive prose guard) is deliberately rendered
    # as plain text instead of \begin{equation}, marked with this comment --
    # that's preserved content, not lost content.
    gen_equations = (
        len(re.findall(r'\\begin\{equation\*?\}', latex_content))
        + len(re.findall(r'% EQUATION-RENDERED-AS-TEXT:', latex_content))
    )

    ieee_authors = len(re.findall(r'\\IEEEauthorblockN\{', latex_content))
    springer_authors_multi = len(re.findall(r'\\author\*?\[', latex_content))
    basic_authors = len(re.findall(r'\\author\{', latex_content))
    if ieee_authors > 0:
        gen_authors = ieee_authors
    elif springer_authors_multi > 0:
        gen_authors = springer_authors_multi
    else:
        gen_authors = basic_authors

    gen_refs = len(re.findall(r'\\bibitem', latex_content))

    errors = []
    if gen_sections < ext_sections:
        errors.append(f"Missing sections: Extracted {ext_sections}, but generated only {gen_sections}.")
    if gen_figures < ext_figures:
        errors.append(f"Missing figures: Extracted {ext_figures}, but generated only {gen_figures}.")
    if gen_tables < ext_tables:
        errors.append(f"Missing tables: Extracted {ext_tables}, but generated only {gen_tables}.")
    if gen_equations < ext_equations:
        errors.append(f"Missing equations: Extracted {ext_equations}, but generated only {gen_equations}.")
    if ext_authors > 0 and gen_authors == 0:
        errors.append(f"Missing authors: Extracted {ext_authors}, but generated 0.")
    if ext_refs > 0 and gen_refs < ext_refs:
        errors.append(f"Missing references: Extracted {ext_refs}, but generated only {gen_refs}.")

    # Abstract: never a \section{}, so it's excluded from ext_sections/
    # gen_sections above and needs its own check, via a coarse length-ratio
    # rather than exact content diffing to stay robust to AI reformatting.
    abstract_sec = next((s for s in sections if (s.get("type") or "").lower() == "abstract"), None)
    ext_abstract_len = len((abstract_sec or {}).get("content", "") or "")
    if ext_abstract_len > 40:
        # Take the LONGEST abstract in the document, not the first. A
        # template's own class shim can define \maketitle to emit
        # "\begin{abstract}\someMacro\end{abstract}", which appears earlier
        # in the file than the real abstract and is a couple of dozen
        # characters long -- matching first reported a truncated abstract
        # for a document whose actual abstract was complete further down
        # (confirmed directly on the sn-jnl template).
        candidates = [
            m.group(1).strip()
            for m in re.finditer(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', latex_content, re.DOTALL)
        ]
        if not candidates:
            m = re.search(r'\\abstract\{(.*)\}', latex_content, re.DOTALL)
            if m:
                candidates = [m.group(1).strip()]
        gen_abstract_len = max((len(c) for c in candidates), default=0)
        if gen_abstract_len < ext_abstract_len * 0.5:
            errors.append(
                f"Missing/truncated abstract: Extracted {ext_abstract_len} characters, "
                f"but generated abstract only has {gen_abstract_len}."
            )

    return errors
