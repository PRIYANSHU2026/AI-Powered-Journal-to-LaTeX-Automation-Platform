import sqlite3
import json
import re
from app.services.template_filler import fill_template

def main():
    conn = sqlite3.connect("autolatex.db")
    cursor = conn.cursor()
    cursor.execute("SELECT sections_json FROM projects ORDER BY created_at DESC LIMIT 1")
    row = cursor.fetchone()
    if not row:
        print("No project")
        return
        
    metadata = json.loads(row[0])
    
    sections = metadata.get("sections") or []
    ext_authors = len([s for s in sections if (s.get("type") or "").lower() == "author"])
    if ext_authors == 0 and metadata.get("authors"):
        raw_authors = str(metadata.get("authors", ""))
        names = []
        for line in raw_authors.split('\n'):
            if '@' in line and len(line) < 60: continue
            if re.search(r'department|university|institute|college|school of', line, re.IGNORECASE): continue
            cleaned = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\d,\s]+$', '', line).strip()
            cleaned = re.sub(r'^[\d¹²³⁴⁵⁶⁷⁸⁹⁰\s]+', '', cleaned).strip()
            if cleaned and len(cleaned) < 50 and not re.search(r'department|email|university', cleaned, re.IGNORECASE):
                names.append(cleaned)
        ext_authors = len(names) if names else 1
        
    print(f"Extracted Authors: {ext_authors}")
    
    latex_content = fill_template(metadata, template_type="springer")
    
    a1 = re.findall(r'\\IEEEauthorblockN\{', latex_content)
    a2 = re.findall(r'\\author\{', latex_content)
    a3 = re.findall(r'\\author\*?\[', latex_content)
    
    print(f"\\IEEEauthorblockN: {len(a1)}")
    print(f"\\author{{: {len(a2)}")
    print(f"\\author*[: {len(a3)}")
    print(f"Total Generated: {len(a1) + len(a2) + len(a3)}")
    
    lines = latex_content.split('\n')
    for i, line in enumerate(lines):
        if '\\author' in line or '\\IEEE' in line:
            print(f"L{i}: {line}")

main()
