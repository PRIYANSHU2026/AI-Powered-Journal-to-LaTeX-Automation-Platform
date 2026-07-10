import re

def _match_section_type(line: str) -> str | None:
    spaceless_line = re.sub(r'\s+', '', line).lower()
    SP_PREFIX = r"^(?:(?:[ivx]+\.?)|(?:\d+(?:\.\d+)*\.?))?"
    SP_PATTERNS = {
        "introduction": [rf"{SP_PREFIX}introduction$"],
        "literature_review": [rf"{SP_PREFIX}(?:literaturereview|relatedwork|background|priorwork)$"],
    }
    for section_type, patterns in SP_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, spaceless_line):
                return section_type
    return None

print(_match_section_type("I.   I NTRODUCTION"))
print(_match_section_type("II.   R ELATED W ORK"))
print(_match_section_type("3. M ethodology"))
