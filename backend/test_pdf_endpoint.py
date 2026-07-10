import requests
import urllib.parse

path = "./storage/uploads/59ea97d2-1bcb-4eab-81a6-0a99887c4c26/documents/521f8eb63fca49bea694be44ecfbc7f3_AI-Driven Financial Wellness_ Unifying Multi-Source Data for Adaptive Spending and Savings Strategies.pdf"
encoded_path = urllib.parse.quote(path)
url = f"http://localhost:8000/api/v1/latex/pdf?path={encoded_path}"

res = requests.get(url)
print("Status Code:", res.status_code)
print("Content-Type:", res.headers.get("Content-Type"))
if res.status_code != 200:
    print("Response:", res.text)
else:
    print("PDF size:", len(res.content))
