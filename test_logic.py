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
        elements.append({"page": 1, "bbox": b["bbox"], "text": text, "type": "paragraph"})

# Classification Order
page1_elements = [e for e in elements if e["page"] == 1]
page1_elements.sort(key=lambda e: (e["bbox"][1], e["bbox"][0]))

print("=== CLASSIFICATION ORDER ===")
for e in page1_elements:
    print(f"Y0: {e['bbox'][1]:.1f} | Text: {e['text'][:40].replace(chr(10), ' ')}")

