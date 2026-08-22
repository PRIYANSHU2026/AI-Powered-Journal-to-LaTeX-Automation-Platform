import os
import re

# 1. Update _HEADING_PATTERNS in document_parser.py
doc_path = "/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/app/services/document_parser.py"
with open(doc_path, "r") as f:
    content = f.read()

# Replace _HEADING_PATTERNS
old_patterns = r"_HEADING_PATTERNS = \[(.*?)\]"
new_patterns = """_HEADING_PATTERNS = [
    ("abstract", [r"(?i)^\\s*abstract\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("keywords", [r"(?i)^\\s*keywords?\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)", r"(?i)^\\s*index\\s+terms?\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)", r"(?i)^\\s*key\\s*words?\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("introduction", [rf"(?i)^\\s*{_PREFIX}introduction\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("literature_review", [rf"(?i)^\\s*{_PREFIX}(?:literature\\s+review|related\\s+work|background|prior\\s+work)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("methodology", [rf"(?i)^\\s*{_PREFIX}(?:methodology|methods?|approach|proposed\\s+(?:method|approach|system|framework|model))\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("experimental_setup", [rf"(?i)^\\s*{_PREFIX}(?:experimental?\\s*(?:setup|design|configuration)|experiments?|implementation|dataset)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("results", [
        rf"(?i)^\\s*{_PREFIX}(?:results?|findings|evaluation|performance|analysis\\s+(?:and|&)\\s+results?)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)",
        rf"(?i)^\\s*{_PREFIX}results?\\s+(?:and|&)\\s+(?:discussion|analysis)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)",
    ]),
    ("discussion", [rf"(?i)^\\s*{_PREFIX}discussion\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("conclusion", [rf"(?i)^\\s*{_PREFIX}(?:conclusions?|summary|concluding\\s+remarks?)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("future_work", [rf"(?i)^\\s*{_PREFIX}(?:future\\s+work|future\\s+directions?|limitations?\\s+(?:and|&)\\s+future)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("acknowledgments", [rf"(?i)^\\s*{_PREFIX}(?:acknowledgm?ents?)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
    ("references", [rf"(?i)^\\s*{_PREFIX}(?:references|bibliography)\\b\\s*(?:[:\\-—\\.]\\s*)?(.*)"]),
]"""
content = re.sub(old_patterns, new_patterns, content, flags=re.DOTALL)

# Replace _match_heading definition
old_match = r"def _match_heading\(text: str\) -> str \| None:[\s\S]*?return None"
new_match = """def _match_heading(text: str) -> tuple[str, str] | None:
    \"\"\"Match text against known section heading patterns. Returns (section_type, remainder_text) or None.\"\"\"
    stripped = text.strip()
    for section_type, patterns in _HEADING_PATTERNS:
        for pattern in patterns:
            m = re.search(pattern, stripped)
            if m:
                return section_type, m.group(1).strip()

    # Spaceless fallback (e.g. "I N T R O D U C T I O N")
    spaceless = re.sub(r'\\s+', '', stripped).lower()
    sp_prefix = r"^(?:(?:[ivx]+\\.?)|(?:\\d+(?:\\.\\d+)*\\.?))?"
    sp_map = {
        "abstract": [r"^abstract$"],
        "keywords": [r"^keywords?:?", r"^indexterms?:?"],
        "introduction": [rf"{sp_prefix}introduction$"],
        "literature_review": [rf"{sp_prefix}(?:literaturereview|relatedwork|background|priorwork)$"],
        "methodology": [rf"{sp_prefix}(?:methodology|methods?|approach|proposed(?:method|approach|system|framework|model))$"],
        "experimental_setup": [rf"{sp_prefix}(?:experimental(?:setup|design|configuration)|experiments?|implementation|dataset)$"],
        "results": [rf"{sp_prefix}(?:results?|findings|evaluation|performance|analysis(?:and|&)results?)$"],
        "discussion": [rf"{sp_prefix}discussion$"],
        "conclusion": [rf"{sp_prefix}(?:conclusions?|summary|concludingremarks?)$"],
        "future_work": [rf"{sp_prefix}(?:futurework|futuredirections?|limitations?(?:and|&)future)$"],
        "acknowledgments": [rf"{sp_prefix}acknowledgm?ents?$"],
        "references": [rf"{sp_prefix}(?:references|bibliography)$"],
    }
    for section_type, patterns in sp_map.items():
        for pattern in patterns:
            if re.search(pattern, spaceless):
                return section_type, ""
    return None"""
content = re.sub(old_match, new_match, content)

# Replace _match_heading calls in document_parser.py
# First author zone check
old_auth_check = """                heading = _match_heading(text)
                if heading:
                    in_author_zone = False
                    first_heading_found = True
                    el["type"] = SECTION
                    el["section_type"] = heading
                    if heading == "references":
                        in_references = True
                    continue"""
new_auth_check = """                heading_match = _match_heading(text)
                if heading_match:
                    section_type, remainder = heading_match
                    in_author_zone = False
                    first_heading_found = True
                    el["type"] = SECTION
                    el["section_type"] = section_type
                    el["remainder_text"] = remainder
                    if section_type == "references":
                        in_references = True
                    continue"""
content = content.replace(old_auth_check, new_auth_check)

# Second section check
old_sec_check = """            # ── Section heading detection ──
            heading = _match_heading(text)
            if heading:
                el["type"] = SECTION
                el["section_type"] = heading
                first_heading_found = True
                if heading == "references":
                    in_references = True
                continue"""
new_sec_check = """            # ── Section heading detection ──
            heading_match = _match_heading(text)
            if heading_match:
                section_type, remainder = heading_match
                el["type"] = SECTION
                el["section_type"] = section_type
                el["remainder_text"] = remainder
                first_heading_found = True
                if section_type == "references":
                    in_references = True
                continue"""
content = content.replace(old_sec_check, new_sec_check)

# Step 2 mapping
old_step2 = """            if t == SECTION:
                sec = SectionElement(
                    id=f"section_{counters['section']:03d}",
                    heading=el["text"],
                    section_type=el["section_type"],
                    level=1,
                    order=order_counter,
                )
                ir.sections.append(sec)
                current_section_id = sec.id
                order_counter += 1"""
new_step2 = """            if t == SECTION:
                remainder = el.get("remainder_text", "")
                header_text = el["text"]
                if remainder and remainder in el["text"]:
                    header_text = el["text"].replace(remainder, "").strip(" -:—.")
                    
                sec = SectionElement(
                    id=f"section_{counters['section']:03d}",
                    heading=header_text if header_text else el["text"],
                    section_type=el["section_type"],
                    level=1,
                    order=order_counter,
                )
                ir.sections.append(sec)
                current_section_id = sec.id
                order_counter += 1
                
                if remainder:
                    counters["paragraph"] += 1
                    para = ParagraphElement(
                        id=f"para_{counters['paragraph']:03d}",
                        content=remainder,
                        page=el.get("page", 1),
                        bbox=BoundingBox(x0=el["bbox"][0], y0=el["bbox"][1], x1=el["bbox"][2], y1=el["bbox"][3]) if "bbox" in el else None,
                        order=order_counter,
                    )
                    ir.paragraphs.append(para)
                    if current_section_id:
                        sec.content_ids.append(para.id)
                    order_counter += 1"""
content = content.replace(old_step2, new_step2)

with open(doc_path, "w") as f:
    f.write(content)
print("Updated document_parser.py")

# 2. Update docx_parser.py
docx_path = "/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/app/services/docx_parser.py"
with open(docx_path, "r") as f:
    content = f.read()

old_docx_sec = """            section_type = _match_heading(text)

            if is_heading or section_type:
                _flush_list()
                in_author_zone = False
                section_counter += 1
                sec_id = f"section_{section_counter:03d}"
                current_section_id = sec_id

                if section_type == "references":
                    in_references = True

                ir.sections.append(SectionElement(
                    id=sec_id,
                    heading=text,
                    section_type=section_type or "other",
                    level=heading_level,
                    order=order_counter,
                ))
                order_counter += 1
                continue"""
new_docx_sec = """            heading_match = _match_heading(text)
            section_type = heading_match[0] if heading_match else None
            remainder = heading_match[1] if heading_match else ""

            if is_heading or section_type:
                _flush_list()
                in_author_zone = False
                section_counter += 1
                sec_id = f"section_{section_counter:03d}"
                current_section_id = sec_id

                if section_type == "references":
                    in_references = True

                header_text = text
                if remainder and remainder in text:
                    header_text = text.replace(remainder, "").strip(" -:—.")

                ir.sections.append(SectionElement(
                    id=sec_id,
                    heading=header_text if header_text else text,
                    section_type=section_type or "other",
                    level=heading_level,
                    order=order_counter,
                ))
                order_counter += 1
                
                if remainder:
                    para_counter += 1
                    para = ParagraphElement(
                        id=f"para_{para_counter:03d}",
                        content=remainder,
                        order=order_counter,
                    )
                    ir.paragraphs.append(para)
                    ir.sections[-1].content_ids.append(para.id)
                    order_counter += 1
                    
                continue"""
content = content.replace(old_docx_sec, new_docx_sec)

with open(docx_path, "w") as f:
    f.write(content)
print("Updated docx_parser.py")
