import fitz
from backend.app.services.document_parser import _reading_order_key, _detect_two_column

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

page_width = page.rect.width
is_two_col = True # Assume true for testing

elements.sort(key=lambda e: _reading_order_key(e, page_width, is_two_col))

for e in elements:
    col = _reading_order_key(e, page_width, is_two_col)[1]
    print(f"Col: {col:2d} | Y0: {e['bbox'][1]:.1f} | Width: {e['bbox'][2]-e['bbox'][0]:.1f} | Text: {e['text'][:40].replace(chr(10), ' ')}")

