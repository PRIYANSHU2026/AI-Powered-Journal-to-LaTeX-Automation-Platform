from app.db.database import SessionLocal
from app.models.project import Project
import json, requests

db = SessionLocal()
project = db.query(Project).order_by(Project.created_at.desc()).first()

payload = {
    "project_id": project.id,
    "latex_content": ""
}
headers = {"Authorization": "Bearer TEST"} # auth may be required... wait.
