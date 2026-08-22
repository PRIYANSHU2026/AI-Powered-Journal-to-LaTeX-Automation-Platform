import re

_PREFIX = r"(?:(?:[IVXivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?\s*"

_HEADING_PATTERNS = [
    ("abstract", [r"(?i)^\s*abstract\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("introduction", [rf"(?i)^\s*{_PREFIX}introduction\b\s*(?:[:\-—\.]\s*)?(.*)"]),
    ("results", [rf"(?i)^\s*{_PREFIX}(?:results?|findings)\b\s*(?:[:\-—\.]\s*)?(.*)"]),
]

texts = [
    "Abstract",
    "Abstract: This is a test",
    "Abstract— This is a test",
    "I. Introduction",
    "II. Results This section shows",
    "Introduction to Programming"
]

for t in texts:
    matched = False
    for section_type, patterns in _HEADING_PATTERNS:
        for p in patterns:
            m = re.search(p, t)
            if m:
                print(f"'{t}' -> {section_type}, remainder: '{m.group(1)}'")
                matched = True
                break
        if matched: break
    if not matched:
        print(f"'{t}' -> NOT MATCHED")
