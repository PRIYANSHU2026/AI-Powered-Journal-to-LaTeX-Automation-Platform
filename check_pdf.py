import fitz

pdf_path = "/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/storage/uploads/30af900f-1b78-429e-9638-3a2482f34211/documents/375d259447ea4975b05dd190a07f4fd1_ Predicting Enzyme Property Alterations- A Machine Learning        Approach to Analyzing Single Mutations .pdf"
doc = fitz.open(pdf_path)
page = doc[0]
blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]

print("Original order from PyMuPDF:")
for i, b in enumerate(blocks):
    if b["type"] != 0: continue
    text = ""
    for l in b.get("lines", []):
        for s in l.get("spans", []):
            text += s.get("text", "")
    text = text.strip()
    if text:
        y0 = b["bbox"][1]
        print(f"[{i:02d}] Y0={y0:.1f} | {text[:50].replace(chr(10), ' ')}")

