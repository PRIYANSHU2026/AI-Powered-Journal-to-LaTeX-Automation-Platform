import sqlite3
import json
import re
from app.services.template_filler import fill_template

def main():
    conn = sqlite3.connect("autolatex.db")
    cursor = conn.cursor()
    cursor.execute("SELECT sections_json FROM projects ORDER BY created_at DESC LIMIT 1")
    row = cursor.fetchone()
    metadata = json.loads(row[0])
    
    latex_content = fill_template(
        metadata, 
        template_type="springer", 
        custom_template_code="""\title{{{TITLE}}}\n\\author{{{AUTHORS}}}\n{{BODY}}"""
    )
    
    a1 = re.findall(r'\\IEEEauthorblockN\{', latex_content)
    a2 = re.findall(r'\\author\{', latex_content)
    a3 = re.findall(r'\\author\*?\[', latex_content)
    
    print(f"\\IEEEauthorblockN: {len(a1)}")
    print(f"\\author{{: {len(a2)}")
    print(f"\\author*[: {len(a3)}")
    print(f"Total Generated: {len(a1) + len(a2) + len(a3)}")

main()
