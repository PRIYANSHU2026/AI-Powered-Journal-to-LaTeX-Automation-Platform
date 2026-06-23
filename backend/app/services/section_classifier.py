"""Local section classifier — detects academic paper sections using regex/keyword matching.

Zero AI. Runs instantly. No Ollama, no LLM, no overheating.
"""

import re
import logging

logger = logging.getLogger(__name__)

# Ordered list of section types and their heading patterns
SECTION_PATTERNS = [
    ("abstract", [
        r"(?i)^[\s]*abstract[\s]*$",
        r"(?i)^[\s]*abstract[\s]*[:\-—]",
    ]),
    ("keywords", [
        r"(?i)^[\s]*keywords?[\s]*[:\-—]",
        r"(?i)^[\s]*index\s+terms?[\s]*[:\-—]",
        r"(?i)^[\s]*key\s*words?[\s]*$",
    ]),
    ("introduction", [
        r"(?i)^[\s]*\d*\.?\s*introduction[\s]*$",
        r"(?i)^[\s]*I\.\s*introduction",
    ]),
    ("literature_review", [
        r"(?i)^[\s]*\d*\.?\s*(?:literature\s+review|related\s+work|background|prior\s+work)[\s]*$",
        r"(?i)^[\s]*II\.\s*(?:literature\s+review|related\s+work|background)",
    ]),
    ("methodology", [
        r"(?i)^[\s]*\d*\.?\s*(?:methodology|methods?|approach|proposed\s+(?:method|approach|system|framework|model))[\s]*$",
        r"(?i)^[\s]*III\.\s*(?:methodology|methods?|approach|proposed)",
    ]),
    ("experimental_setup", [
        r"(?i)^[\s]*\d*\.?\s*(?:experimental?\s*(?:setup|design|configuration)|experiments?|implementation|dataset)[\s]*$",
        r"(?i)^[\s]*IV\.\s*(?:experimental?\s*setup|experiments?|implementation)",
    ]),
    ("results", [
        r"(?i)^[\s]*\d*\.?\s*(?:results?|findings|evaluation|performance|analysis\s+(?:and|&)\s+results?)[\s]*$",
        r"(?i)^[\s]*V\.\s*(?:results?|findings|evaluation|performance)",
        r"(?i)^[\s]*\d*\.?\s*results?\s+(?:and|&)\s+(?:discussion|analysis)[\s]*$",
    ]),
    ("discussion", [
        r"(?i)^[\s]*\d*\.?\s*discussion[\s]*$",
        r"(?i)^[\s]*VI\.\s*discussion",
    ]),
    ("conclusion", [
        r"(?i)^[\s]*\d*\.?\s*(?:conclusions?|summary|concluding\s+remarks?)[\s]*$",
        r"(?i)^[\s]*VII\.\s*(?:conclusions?|summary)",
    ]),
    ("future_work", [
        r"(?i)^[\s]*\d*\.?\s*(?:future\s+work|future\s+directions?|limitations?\s+(?:and|&)\s+future)[\s]*$",
    ]),
    ("acknowledgments", [
        r"(?i)^[\s]*\d*\.?\s*(?:acknowledgm?ents?)[\s]*$",
    ]),
    ("references", [
        r"(?i)^[\s]*\d*\.?\s*(?:references|bibliography)[\s]*$",
        r"(?i)^[\s]*VIII\.\s*references",
    ]),
]


def _is_heading_line(line: str) -> bool:
    """Check if a line looks like a section heading (short, possibly uppercase/numbered)."""
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return False
    # Roman numeral pattern: "IV. Something"
    if re.match(r"^[IVXivx]+\.\s+\w", stripped):
        return True
    # Numbered pattern: "3. Something" or "3.1 Something"
    if re.match(r"^\d+(\.\d+)?\s+\w", stripped):
        return True
    # Short all-caps or title-case line
    if len(stripped) < 60 and (stripped.isupper() or stripped.istitle()):
        return True
    return False


def _match_section_type(line: str) -> str | None:
    """Try to match a line against known section heading patterns."""
    for section_type, patterns in SECTION_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, line):
                return section_type
    return None


def _extract_title(lines: list[str]) -> tuple[str, int]:
    """Extract paper title from the first few lines."""
    title_lines = []
    title_end = 0

    for i, line in enumerate(lines[:20]):  # Title is usually in first 20 lines
        stripped = line.strip()
        if not stripped:
            if title_lines:
                title_end = i
                break
            continue

        # Stop if we hit an author-like line (contains email or department)
        if re.search(r"@|department|university|institute|college|email|orcid", stripped, re.IGNORECASE):
            title_end = i
            break

        # Stop if we hit a section heading
        if _match_section_type(stripped):
            title_end = i
            break

        # First non-empty lines are likely the title
        if len(title_lines) < 3:
            title_lines.append(stripped)
        else:
            title_end = i
            break

    return " ".join(title_lines), title_end


def _extract_authors_block(lines: list[str], start: int) -> tuple[str, int]:
    """Extract the author information block."""
    author_lines = []
    end = start

    for i in range(start, min(start + 30, len(lines))):
        stripped = lines[i].strip()
        if not stripped:
            if author_lines:
                end = i
                # Keep going through blank lines in case authors continue
                continue
            continue

        # Stop if we hit a known section
        if _match_section_type(stripped):
            end = i
            break

        # Author block typically contains emails, departments, universities
        is_author_content = bool(re.search(
            r"@|department|university|institute|college|email|orcid|author|\d{4}-\d{4}",
            stripped, re.IGNORECASE
        ))

        if is_author_content or (not author_lines and len(stripped) < 80):
            author_lines.append(stripped)
            end = i + 1
        elif author_lines and len(stripped) < 100:
            author_lines.append(stripped)
            end = i + 1
        else:
            break

    return "\n".join(author_lines), end


def classify_sections(text: str) -> dict:
    """Classify extracted text into academic paper sections.
    
    Returns a dict with:
    {
        "title": "...",
        "authors": "...",
        "sections": [
            {"type": "abstract", "heading": "Abstract", "content": "..."},
            {"type": "keywords", "heading": "Keywords", "content": "..."},
            {"type": "introduction", "heading": "Introduction", "content": "..."},
            ...
        ]
    }
    """
    lines = text.split("\n")

    # Extract title
    title, title_end = _extract_title(lines)

    # Extract authors block
    authors, authors_end = _extract_authors_block(lines, title_end)

    # Now scan for section headings from after the authors block
    sections = []
    current_section = None
    current_content_lines = []
    current_heading = ""

    for i in range(authors_end, len(lines)):
        line = lines[i]
        stripped = line.strip()

        section_type = _match_section_type(stripped)

        if section_type:
            # Save previous section
            if current_section:
                content = "\n".join(current_content_lines).strip()
                if content:
                    sections.append({
                        "type": current_section,
                        "heading": current_heading,
                        "content": content,
                    })

            current_section = section_type
            current_heading = stripped
            current_content_lines = []
        else:
            current_content_lines.append(line)

    # Save last section
    if current_section and current_content_lines:
        content = "\n".join(current_content_lines).strip()
        if content:
            sections.append({
                "type": current_section,
                "heading": current_heading,
                "content": content,
            })

    # If no sections were detected, put everything in a single "content" section
    if not sections:
        remaining = "\n".join(lines[authors_end:]).strip()
        if remaining:
            sections.append({
                "type": "other",
                "heading": "Content",
                "content": remaining,
            })

    # Extract keywords from abstract section if embedded
    for sec in sections:
        if sec["type"] == "abstract":
            kw_match = re.search(
                r"(?i)(?:keywords?|index\s+terms?)[\s]*[:\-—]\s*(.+?)(?:\n\n|\Z)",
                sec["content"],
                re.DOTALL,
            )
            if kw_match:
                kw_text = kw_match.group(1).strip()
                # Remove the keywords from abstract content
                sec["content"] = sec["content"][:kw_match.start()].strip()
                # Check if keywords section already exists
                has_kw = any(s["type"] == "keywords" for s in sections)
                if not has_kw:
                    # Insert keywords section right after abstract
                    idx = sections.index(sec) + 1
                    sections.insert(idx, {
                        "type": "keywords",
                        "heading": "Keywords",
                        "content": kw_text,
                    })

    logger.info(f"Classified {len(sections)} sections from text ({len(text)} chars)")

    return {
        "title": title,
        "authors": authors,
        "sections": sections,
    }


# Section type to display name mapping
SECTION_DISPLAY_NAMES = {
    "abstract": "Abstract",
    "keywords": "Keywords",
    "introduction": "Introduction",
    "literature_review": "Literature Review",
    "methodology": "Methodology",
    "experimental_setup": "Experimental Setup",
    "results": "Results",
    "discussion": "Discussion",
    "conclusion": "Conclusion",
    "future_work": "Future Work",
    "acknowledgments": "Acknowledgments",
    "references": "References",
    "other": "Other",
}
