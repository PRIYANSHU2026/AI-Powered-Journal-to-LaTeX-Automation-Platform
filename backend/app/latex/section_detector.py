"""Section detection from extracted document text."""

import re
import json
import logging

logger = logging.getLogger(__name__)

# Common section header patterns in academic papers
SECTION_PATTERNS = [
    (r"(?i)^(?:I\.|1\.)?\s*abstract\s*$", "abstract"),
    (r"(?i)^(?:keywords?|key\s*words?|index\s*terms?)\s*[:\-]?\s*", "keywords"),
    (r"(?i)^(?:I+\.?\s*)?introduction\s*$", "introduction"),
    (r"(?i)^(?:I+\.?\s*)?(?:related\s*work|literature\s*review|background)\s*$", "literature_review"),
    (r"(?i)^(?:I+\.?\s*)?(?:method(?:ology)?|approach|proposed\s*(?:method|approach|system))\s*$", "methodology"),
    (r"(?i)^(?:I+\.?\s*)?(?:experiment(?:al)?(?:\s*setup)?|implementation)\s*$", "experimental_setup"),
    (r"(?i)^(?:I+\.?\s*)?(?:results?(?:\s*and\s*discussion)?|evaluation|findings)\s*$", "results"),
    (r"(?i)^(?:I+\.?\s*)?discussion\s*$", "discussion"),
    (r"(?i)^(?:I+\.?\s*)?(?:conclusion|concluding\s*remarks?|summary)\s*$", "conclusion"),
    (r"(?i)^(?:I+\.?\s*)?(?:future\s*work|future\s*directions?)\s*$", "future_work"),
    (r"(?i)^(?:references?|bibliography)\s*$", "references"),
    (r"(?i)^(?:acknowledg(?:e)?ments?)\s*$", "acknowledgments"),
    (r"(?i)^(?:appendix|appendices)\s*", "appendix"),
]


def detect_sections_rule_based(text: str) -> dict:
    """
    Detect paper sections using rule-based regex matching.

    Returns a structured dict with title, abstract, keywords, sections, and references.
    """
    lines = text.split("\n")
    result = {
        "title": "",
        "abstract": "",
        "keywords": [],
        "sections": [],
        "references": [],
    }

    current_section = None
    current_content = []
    title_candidates = []

    # First pass: detect title (usually first non-empty lines before abstract)
    in_preamble = True

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if in_preamble and title_candidates:
                in_preamble = False
            continue

        # Check if this line matches any section header
        section_type = _match_section_header(stripped)

        if section_type:
            # Save previous section
            if current_section:
                _save_section(result, current_section, "\n".join(current_content))

            current_section = section_type
            current_content = []
            in_preamble = False
        elif in_preamble:
            title_candidates.append(stripped)
        elif current_section:
            current_content.append(stripped)

    # Save last section
    if current_section:
        _save_section(result, current_section, "\n".join(current_content))

    # Extract title from preamble
    if title_candidates:
        result["title"] = " ".join(title_candidates[:3])  # Title is usually first 1-3 lines

    return result


def _match_section_header(line: str) -> str | None:
    """Check if a line matches a known section header pattern."""
    for pattern, section_type in SECTION_PATTERNS:
        if re.match(pattern, line):
            return section_type
    # Check for numbered sections like "1. Introduction" or "II. Related Work"
    numbered = re.match(r"^(?:\d+\.?\s+|[IVX]+\.?\s+)(.+)$", line)
    if numbered:
        heading = numbered.group(1).strip()
        for pattern, section_type in SECTION_PATTERNS:
            clean_pattern = pattern.replace("(?:I+\\.?\\s*)?", "").replace("(?i)^", "(?i)^")
            if re.match(f"(?i)^{re.escape(heading)}$", heading):
                return section_type
    return None


def _save_section(result: dict, section_type: str, content: str) -> None:
    """Save a detected section to the result structure."""
    content = content.strip()
    if not content:
        return

    if section_type == "abstract":
        result["abstract"] = content
    elif section_type == "keywords":
        # Parse keywords from comma/semicolon separated list
        keywords = re.split(r"[,;]", content)
        result["keywords"] = [kw.strip() for kw in keywords if kw.strip()]
    elif section_type == "references":
        # Parse individual references
        refs = re.split(r"\n\[?\d+\]?\s*", content)
        result["references"] = [ref.strip() for ref in refs if ref.strip()]
    else:
        result["sections"].append({
            "type": section_type,
            "heading": section_type.replace("_", " ").title(),
            "content": content,
            "subsections": [],
        })
