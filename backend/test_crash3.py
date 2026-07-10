import sqlite3
import requests
from app.core.security import create_access_token
from app.core.config import settings
from datetime import timedelta

def main():
    conn = sqlite3.connect("autolatex.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, owner_id FROM project ORDER BY created_at DESC LIMIT 1")
    row = cursor.fetchone()
    if not row:
        print("No project found.")
        return
        
    project_id, user_id = row
    print(f"Project ID: {project_id}, User ID: {user_id}")
    
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": str(user_id)}, expires_delta=access_token_expires
    )
    
    print("Calling compile...")
    res = requests.post("http://localhost:8000/api/v1/latex/compile", 
        headers={"Authorization": f"Bearer {token}"},
        json={"project_id": project_id, "latex_content": "\\documentclass{article}\\begin{document}Test\\end{document}"}
    )
    print(res.status_code)
    print(res.text)

main()
