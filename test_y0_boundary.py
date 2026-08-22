import fitz
import re

pdf_path = "/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/storage/uploads/30af900f-1b78-429e-9638-3a2482f34211/documents/375d259447ea4975b05dd190a07f4fd1_ Predicting Enzyme Property Alterations- A Machine Learning        Approach to Analyzing Single Mutations .pdf"
doc = fitz.open(pdf_path)
page = doc[0]
blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]

elements = []
for b in blocks:
    if b["type"] != 0: continue
    text = ""
    for l in b.get("lines", []):
        for s in l.get("spans", []):
            text += s.get("text", "")
    text = text.strip()
    if text:
        elements.append({"page": 1, "bbox": b["bbox"], "text": text})

_HEADING_PATTERNS = [
    (r'^(?:abstract|a b s t r a c t)\b', 'abstract'),
    (r'^(?:keywords|index terms)\b', 'keywords'),
    (r'^(?:\d+\.?\s*)?introduction\b', 'introduction'),
]

def _match_heading(text: str):
    t = text.strip().lower()
    for pat, sec_type in _HEADING_PATTERNS:
        match = re.search(pat, t)
        if match:
            return sec_type, text[match.end():].strip(" -:—.")
    return None

abstract_y0 = float('inf')
for el in elements:
    if _match_heading(el["text"]):
        abstract_y0 = min(abstract_y0, el["bbox"][1])

print(f"Abstract/Heading Y0 boundary: {abstract_y0}")

for el in elements:
    zone = "HEADER" if el["bbox"][1] < abstract_y0 else "BODY"
    print(f"[{zone}] Y0={el['bbox'][1]:.1f} | Text: {el['text'][:40].replace(chr(10), ' ')}")

