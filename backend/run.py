import uvicorn
import threading
import webbrowser
import time
import os
import sys

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.main import app

def open_browser():
    time.sleep(1.5)
    webbrowser.open_new("http://127.0.0.1:5000")

# Setup static file serving for the frontend
if hasattr(sys, '_MEIPASS'):
    # Running in a PyInstaller bundle
    base_dir = sys._MEIPASS
else:
    # Running in normal Python environment
    base_dir = os.path.dirname(os.path.abspath(__file__))

dist_path = os.path.join(base_dir, 'frontend_dist')

if os.path.exists(dist_path):
    app.mount("/assets", StaticFiles(directory=os.path.join(dist_path, "assets")), name="assets")
    
    # We need a catch-all route for the React SPA.
    # FastAPI processes routes in order. We can add a fallback exception handler for 404s
    # to serve the index.html for unknown non-API routes.
    
    # Store the original exception handler to not break other 404s
    original_handler = app.exception_handlers.get(404) or app.exception_handlers.get(StarletteHTTPException)

    @app.exception_handler(StarletteHTTPException)
    async def custom_http_exception_handler(request, exc):
        if exc.status_code == 404:
            if not request.url.path.startswith("/api") and not request.url.path.startswith("/docs"):
                # Try to serve a specific file from dist_path first (e.g., /vite.svg, /favicon.ico, etc.)
                req_path = request.url.path.lstrip("/")
                if req_path:
                    file_path = os.path.join(dist_path, req_path)
                    if os.path.isfile(file_path):
                        return FileResponse(file_path)
                
                # SPA fallback: Serve index.html for unknown routes (e.g. /dashboard)
                index_file = os.path.join(dist_path, "index.html")
                if os.path.exists(index_file):
                    return FileResponse(index_file)
        if original_handler:
            return await original_handler(request, exc)
        return await app.router.default_exception_handler(request, exc)
        
    @app.get("/")
    async def serve_index():
        return FileResponse(os.path.join(dist_path, "index.html"))

if __name__ == '__main__':
    # Start the browser thread
    threading.Thread(target=open_browser, daemon=True).start()
    
    # Start the uvicorn server
    uvicorn.run(app, host="127.0.0.1", port=5000)
