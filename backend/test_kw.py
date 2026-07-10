import re
text = """Abstract
This is an abstract.
Keywords: ML, AI, NLP.

Introduction
This is the introduction.
"""
kw_match = re.search(r"(?i)(?:keywords?|index\s+terms?)[\s]*[:\-—]\s*(.+?)(?:\n\n|\Z)", text, re.DOTALL)
if kw_match:
    print(repr(kw_match.group(1)))
