import sys
import os
import re

text = """Predicting Enzyme Property Alterations: A Machine Learning Approach to Analyzing Single Mutations

Himanshu Tiwari 4
PG Student, Dept. of CSIE
National Taiwan University of Science and Technology, Taiwan
Email: nomails1337@gmail.com

S. Ambareesh 2
Professor, Dept. of Artificial Intelligence and Machine Learning
Sir M. Visvesvaraya Institute of Technology, Bengaluru, India
Email: ambihce@gmail.com

Abstract—This paper explores..."""

elements = []
for p in text.split("\n\n"):
    for line in p.split("\n"):
        if line.strip():
            elements.append({"page": 1, "text": line.strip(), "font_size": 14 if "Predicting" in line else 12, "type": "PARAGRAPH", "bbox": [0,0,0,0]})

max_font_p1 = max(e["font_size"] for e in elements)
title_found = False
in_author_zone = False
first_heading_found = False

authors = []

for el in elements:
    if el["type"] != "PARAGRAPH":
        continue
    text = el["text"]
    font_size = el["font_size"]
    page = el["page"]

    if page == 1 and not title_found and not first_heading_found:
        if font_size >= max_font_p1 - 1 and len(text) < 300:
            title_found = True
            in_author_zone = True
            continue

    if in_author_zone and page == 1:
        # Mock _match_heading
        heading = "abstract" if "Abstract" in text else None
        if heading:
            in_author_zone = False
            first_heading_found = True
            continue

        subtype = "name"
        if re.search(r'@\S+\.\S+', text) and len(text) < 80:
            subtype = "email"
        elif re.search(r'orcid|0000-\d{4}', text, re.IGNORECASE):
            subtype = "orcid"
        elif re.search(r'department|university|institute|college|school of', text, re.IGNORECASE):
            subtype = "affiliation"

        authors.append({"content": text, "subtype": subtype})

print("Authors:", authors)
