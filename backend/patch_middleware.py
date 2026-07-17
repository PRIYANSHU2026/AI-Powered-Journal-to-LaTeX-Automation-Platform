import sys
content = open('app/main.py').read()
if 'from fastapi import Request' not in content:
    content = content.replace('from fastapi import FastAPI', 'from fastapi import FastAPI, Request')

middleware_code = """
import json
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from fastapi.responses import JSONResponse

class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Read body
        body = b""
        if request.method in ("POST", "PUT", "PATCH"):
            body = await request.body()
            
            # Repopulate body for downstream
            async def receive():
                return {"type": "http.request", "body": body}
            request._receive = receive

        response = await call_next(request)
        
        if response.status_code == 422:
            # We can't easily read response body here without consuming it,
            # but we can log the request body!
            with open("422_errors.log", "a") as f:
                f.write(f"422 ERROR on {request.url.path}\\n")
                f.write(f"REQUEST BODY: {body.decode(errors='ignore')}\\n\\n")
        return response

app.add_middleware(LoggingMiddleware)
"""

if 'LoggingMiddleware' not in content:
    # Insert before app.include_router
    content = content.replace('app.include_router(api_router)', middleware_code + '\napp.include_router(api_router)')
    open('app/main.py', 'w').write(content)
