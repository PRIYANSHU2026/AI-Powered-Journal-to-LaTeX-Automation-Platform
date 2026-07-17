"""Main API v1 router aggregating all endpoint routers."""

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.upload import router as upload_router
from app.api.v1.projects import router as projects_router
from app.api.v1.templates import router as templates_router
from app.api.v1.latex import router as latex_router
from app.api.v1.exports import router as exports_router
from app.api.v1.chat import router as chat_router
from app.api.v1.validate import router as validate_router
from app.api.v1.system import router as system_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router, prefix="/auth", tags=["Authentication"])
router.include_router(upload_router, prefix="/upload", tags=["Upload"])
router.include_router(projects_router, prefix="/projects", tags=["Projects"])
router.include_router(templates_router, prefix="/templates", tags=["Templates"])
router.include_router(latex_router, prefix="/latex", tags=["LaTeX"])
router.include_router(exports_router, prefix="/exports", tags=["Exports"])
router.include_router(chat_router, prefix="/chat", tags=["AI Chat"])
router.include_router(validate_router, prefix="/validate", tags=["Validation"])
router.include_router(system_router, prefix="/system", tags=["System & AI Setup"])
