"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core import settings
from app.db import engine
from app.db.base import Base
from app.api.v1.router import router as api_router

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")

    # Create storage directories
    settings.ensure_directories()

    # Create database tables (for development)
    async with engine.begin() as conn:
        # Import all models so they're registered with Base.metadata
        import app.models  # noqa: F401
        await conn.run_sync(Base.metadata.create_all)

    logger.info(f"Database: {settings.DB_TYPE}")
    logger.info(f"LLM Provider: {settings.LLM_PROVIDER}")

    # Seed built-in templates
    await _seed_templates()

    yield

    # Shutdown
    await engine.dispose()
    logger.info("Application shutdown complete")


async def _seed_templates():
    """Seed built-in journal templates into the database."""
    from app.db import async_session_factory
    from app.models.template import Template
    from app.journal_templates.ieee import IEEE_CONFIG
    from app.journal_templates.springer import SPRINGER_CONFIG
    from app.journal_templates.acm import ACM_CONFIG
    from app.journal_templates.elsevier import ELSEVIER_CONFIG
    from app.journal_templates.nature import NATURE_CONFIG
    from sqlalchemy import select

    configs = [IEEE_CONFIG, SPRINGER_CONFIG, ACM_CONFIG, ELSEVIER_CONFIG, NATURE_CONFIG]

    async with async_session_factory() as db:
        for config in configs:
            # Check if template already exists
            result = await db.execute(
                select(Template).where(Template.journal_type == config["journal_type"])
            )
            existing = result.scalars().first()
            if not existing:
                template = Template(
                    name=config["name"],
                    journal_type=config["journal_type"],
                    documentclass=config["documentclass"],
                    description=config.get("description", ""),
                    packages=config.get("packages", []),
                    citation_style=config.get("citation_style"),
                    bibliography_style=config.get("bibliography_style"),
                    page_layout=config.get("page_layout"),
                    is_builtin=True,
                    template_code=config.get("template_code", ""),
                )
                db.add(template)
        await db.commit()
    logger.info("Built-in templates seeded")


# Create FastAPI application
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI-Powered Journal-to-LaTeX Automation Platform",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routes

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
                f.write(f"422 ERROR on {request.url.path}\n")
                f.write(f"REQUEST BODY: {body.decode(errors='ignore')}\n\n")
        return response

app.add_middleware(LoggingMiddleware)

app.include_router(api_router)


# Global exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "message": str(exc) if settings.DEBUG else "An unexpected error occurred"},
    )


# Health check
@app.get("/health")
async def health_check():
    """Application health check endpoint."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "db_type": settings.DB_TYPE,
        "llm_provider": settings.LLM_PROVIDER,
    }
