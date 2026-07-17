import sys
content = open('app/main.py').read()
if 'from fastapi.exceptions import RequestValidationError' in content:
    replacement = """
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi import Request

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    with open("validation_errors.log", "a") as f:
        f.write(f"VALIDATION ERROR: {exc.errors()}\\n")
        f.write(f"REQUEST BODY: {await request.body()}\\n")
    return JSONResponse(status_code=422, content={"detail": exc.errors()})
"""
    # Replace the old exception handler
    import re
    content = re.sub(r'from fastapi\.exceptions import RequestValidationError.*?(?=\napp = FastAPI\()', replacement, content, flags=re.DOTALL)
    open('app/main.py', 'w').write(content)
