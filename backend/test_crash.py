import requests

# 1. Login to get token
res = requests.post("http://localhost:8000/api/v1/auth/login", json={"email": "test@test.com", "password": "password"})
if res.status_code != 200:
    # try registering
    requests.post("http://localhost:8000/api/v1/auth/register", json={"email": "test@test.com", "password": "password", "full_name": "Test User"})
    res = requests.post("http://localhost:8000/api/v1/auth/login", json={"email": "test@test.com", "password": "password"})

token = res.json().get("access_token")

# 2. Get projects
res = requests.get("http://localhost:8000/api/v1/projects", headers={"Authorization": f"Bearer {token}"})
projects = res.json()
if not projects:
    print("No projects found")
    exit(0)

project_id = projects[0]["id"]

# 3. Call compile
print("Calling compile...")
res = requests.post("http://localhost:8000/api/v1/latex/compile", 
    headers={"Authorization": f"Bearer {token}"},
    json={"project_id": project_id, "latex_content": "\\documentclass{article}\\begin{document}Test\\end{document}"}
)
print(res.status_code)
print(res.text)
