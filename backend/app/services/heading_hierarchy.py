"""Section-hierarchy building.

Two different concerns get conflated easily and shouldn't be:

  Structure  — where a heading nests (level, parent) — comes ONLY from the
               source document's own numbering ("5", "5.7", "5.7.1"). It is
               never reshaped to match a canonical outline.

  Category   — what a section semantically is (introduction/methodology/...)
               — is used for template mapping and labeling, never for
               rewriting or discarding a heading's own text.

A subsection with no recognized category (e.g. "5.7 Tools and Technologies")
inherits one from its nearest ancestor that has one, purely for downstream
classification — its heading is never renamed and it is never promoted to a
top-level section just because "Tools and Technologies" isn't in anyone's
taxonomy. If no ancestor has a category either, it's left "uncategorized"
rather than guessed at.

    Source Structure First -> Semantic Classification Second
    -> Template Mapping Third -> LaTeX Generation Last
"""

import json
import logging
import re
from typing import Optional

from app.models.document_ir import DocumentIR, SectionElement

logger = logging.getLogger(__name__)

_NAME_TOKEN_RE = re.compile(r"^[A-Z][a-zA-Z.'\-]*\.?$")


def _numbering_depth(numbering: str) -> int:
    """"5" -> 1, "5.7" -> 2, "5.7.1" -> 3. No numbering -> top level (1)."""
    if not numbering:
        return 1
    return numbering.count(".") + 1


def build_section_hierarchy(ir: DocumentIR) -> DocumentIR:
    """Compute level/parent_id from each section's numbering, and have any
    section without its own category inherit one from the nearest ancestor
    that has one — without ever touching heading text or reordering sections.
    """
    ordered = sorted(ir.sections, key=lambda s: s.order)

    # 1. Levels from numbering depth.
    for sec in ordered:
        sec.level = _numbering_depth(sec.numbering) if sec.numbering else 1

    # 2. Parent linkage: nearest PRECEDING section whose level is exactly
    # one less than this section's level (a running stack of open ancestors).
    stack: list[SectionElement] = []
    for sec in ordered:
        while stack and stack[-1].level >= sec.level:
            stack.pop()
        sec.parent_id = stack[-1].id if stack else None
        stack.append(sec)

    # 3. Category inheritance — walk each section's parent chain looking for
    # the nearest ancestor that already has a category.
    by_id = {s.id: s for s in ir.sections}
    for sec in ordered:
        if sec.section_type:
            sec.category_source = sec.category_source or "original"
            continue
        ancestor_id = sec.parent_id
        inherited = None
        while ancestor_id:
            ancestor = by_id.get(ancestor_id)
            if ancestor is None:
                break
            if ancestor.section_type:
                inherited = ancestor.section_type
                break
            ancestor_id = ancestor.parent_id
        if inherited:
            sec.section_type = inherited
            sec.category_source = "inherited"
        else:
            sec.section_type = "uncategorized"
            sec.category_source = "uncategorized"
            sec.category_confidence = 0.0

    return ir


def looks_like_generic_heading(
    text: str,
    is_bold: bool = False,
    font_size: Optional[float] = None,
    body_font_size: Optional[float] = None,
) -> bool:
    """Fallback heading detector for headings outside the known taxonomy
    (e.g. "Previous Studies", "Tools and Technologies") — catches them by
    visual prominence (bold / larger font / ALL CAPS / numbered prefix)
    instead of silently merging their content into whatever section came
    before them.
    """
    stripped = text.strip()
    if not stripped or len(stripped) > 80:
        return False
    if stripped.count(" ") > 10:
        return False  # headings are short phrases, not full sentences
    if looks_like_person_name(stripped):
        return False  # e.g. "Priyanshu Tiwari 1" — an author name, not a heading
    if re.match(r'^\(?\d+\)\s', stripped):
        return False  # "1) Data Integration:" — an enumerated sub-point inside a
        # section's prose, not a heading (real numbered headings use "1."/"I.")
    if stripped.endswith(('.', ',', ';', ':')):
        return False  # trailing punctuation (including a label-style colon) means
        # mid-sentence or list-item text, not a heading — even with a numbered
        # prefix: "1. Data Collection:" is a step label, not "1. Section Name"
    if stripped.startswith('(') and stripped.endswith(')'):
        return False  # a parenthetical gloss/abbreviation ("(WER)"), never a
        # standalone heading on its own — without this, a short all-caps
        # table cell like "(WER)" would pass via the is_all_caps check below

    num_match = re.match(r'^(?:([IVXLC]+)\.|(\d+(?:\.\d+)*)\.?)\s+[A-Z0-9]', stripped)
    # A multi-level dotted number ("5.7", "5.7.1") is essentially unique to
    # real document structure — running prose and list items never use a
    # decimal-point numbering scheme — so it's trusted on its own. A bare
    # single-level number ("1", "5", a roman numeral) is far more ambiguous:
    # it's just as likely to be a numbered list item embedded in prose
    # ("1. Integration of Voice Biometrics into an existing system...") as a
    # genuine heading, so on its own it now also needs the same visual
    # distinction from body text that a real section heading actually has.
    has_multilevel_numbering = bool(num_match and num_match.group(2) and "." in num_match.group(2))
    is_all_caps = (
        stripped.isupper()
        and len(re.sub(r'[^A-Za-z]', '', stripped)) >= 4  # rejects short all-caps
        # noise like "N/A"/"TBD" or a stray 2-3 letter table cell
    )
    is_visually_prominent = (
        is_bold
        or is_all_caps
        or (font_size is not None and body_font_size and body_font_size > 0 and font_size > body_font_size * 1.1)
    )
    return has_multilevel_numbering or is_visually_prominent


def looks_like_person_name(text: str) -> bool:
    raw = text.strip()
    has_trailing_digit = bool(re.search(r'\s+\d{1,2}$', raw))
    stripped = re.sub(r'\s+\d{1,2}$', '', raw)
    if not stripped or stripped.isupper():
        return False
    tokens = stripped.split()
    if not (1 < len(tokens) <= 4):
        return False
    if not all(_NAME_TOKEN_RE.match(t) for t in tokens):
        return False
    has_initial = any(re.match(r'^[A-Z]\.$', t) for t in tokens)
    return has_trailing_digit or has_initial


async def resolve_unknown_categories(ir: DocumentIR) -> DocumentIR:
    """Best-effort LLM classification for sections that inherited no
    category from any ancestor. Fails open on any error, unavailability, or
    unparseable response — a section is simply left "uncategorized" rather
    than guessing wrong or raising.
    """
    # Capped defensively: each section costs one httpx call with a 120s
    # timeout (see OllamaProvider.generate) — if Ollama is technically
    # "available" but slow/hanging, this bounds the worst case instead of
    # blocking upload for a document with many uncategorized sections.
    uncategorized = [s for s in ir.sections if s.category_source == "uncategorized"][:10]
    if not uncategorized:
        return ir

    from app.ai.ollama_provider import OllamaProvider

    provider = OllamaProvider()
    try:
        if not await provider.is_available():
            return ir
    except Exception:
        return ir

    taxonomy = [
        "introduction", "literature_review", "methodology", "results",
        "discussion", "conclusion", "future_work", "acknowledgments",
        "dataset", "experimental_setup", "implementation",
    ]
    system_prompt = (
        "Classify this research-paper section heading into exactly one of: "
        f"{', '.join(taxonomy)}. "
        'Respond with ONLY JSON: {"category": "...", "confidence": 0.0-1.0}'
    )

    for sec in uncategorized:
        try:
            response = await provider.generate(
                prompt=f'Heading: "{sec.heading}"',
                system_prompt=system_prompt,
                temperature=0.1,
                max_tokens=200,
            )
            data = json.loads(response.strip())
            category = data.get("category")
            confidence = float(data.get("confidence", 0))
            if category:
                sec.section_type = category
                sec.category_source = "llm"
                sec.category_confidence = confidence
        except Exception as e:
            logger.warning(f"resolve_unknown_categories failed for section {sec.id}: {e}")
            continue

    return ir
