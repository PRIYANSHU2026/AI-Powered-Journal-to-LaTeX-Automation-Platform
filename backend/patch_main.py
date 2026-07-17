import sys
content = open('app/main.py').read()
if 'from fastapi.exceptions import RequestValidationError' not in content:
    replacement = """
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi import Request

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    print(f"VALIDATION ERROR: {exc.errors()}", flush=True)
    print(f"REQUEST BODY: {await request.body()}", flush=True)
    return JSONResponse(status_code=422, content={"detail": exc.errors()})
"""
    content = content.replace("app = FastAPI(", replacement + "\napp = FastAPI(")
    open('app/main.py', 'w').write(content)
