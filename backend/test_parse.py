import re

def _escape_latex(text): return text

def _format_references_bibitem(references_text: str) -> str:
    if not references_text.strip():
        return ""
    text = re.sub(r'(?<!^)(?<!\n)\s*(\[\d{1,3}\]|\b\d{1,3}\.\s|(?<!\()\b\d{1,3}\))', r'\n\1', references_text.strip())
    lines = text.split("\n")
    items = []
    current_ref = []
    ref_count = 0
    for line in lines:
        stripped = line.strip()
        if not stripped:
            if current_ref:
                ref_count += 1
                items.append(f"\\bibitem{{ref{ref_count}}} " + " ".join(current_ref))
                current_ref = []
            continue
        if re.match(r"^\[\d{1,3}\]|^\d{1,3}\.\s|^\d{1,3}\)", stripped):
            if current_ref:
                ref_count += 1
                items.append(f"\\bibitem{{ref{ref_count}}} " + " ".join(current_ref))
            cleaned = re.sub(r"^\[\d{1,3}\]\s*|^\d{1,3}\.\s*|^\d{1,3}\)\s*", "", stripped)
            current_ref = [cleaned]
        else:
            current_ref.append(stripped)
    if current_ref:
        ref_count += 1
        items.append(f"\\bibitem{{ref{ref_count}}} " + " ".join(current_ref))
    return "\n".join(items)

test_text = """1) Y. YANG ET AL., "NONINVASIVE" 2)T. LIU ET AL., "NUMERICAL" 3)X. WANG """
print("TEST 1:")
print(_format_references_bibitem(test_text))

test_text2 = "Some text before \n 1) First \n 2) Second"
print("\nTEST 2:")
print(_format_references_bibitem(test_text2))

