"""Application configuration using Pydantic Settings."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    APP_NAME: str = "AutoLaTeX Research Assistant"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database
    DB_TYPE: str = "sqlite"
    SQLITE_URL: str = "sqlite+aiosqlite:///./autolatex.db"
    DATABASE_URL: str = "postgresql+asyncpg://user:password@localhost:5432/autolatex"

    @property
    def db_url(self) -> str:
        """Return the appropriate database URL based on DB_TYPE."""
        if self.DB_TYPE == "sqlite":
            return self.SQLITE_URL
        return self.DATABASE_URL

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Security
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    # LLM Provider
    LLM_PROVIDER: str = "ollama"

    # Ollama
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"
    OLLAMA_VISION_MODEL: str = "llava"

    # OpenAI
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"

    # Gemini
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"

    # Storage
    STORAGE_PATH: str = "./storage"
    UPLOAD_PATH: str = "./storage/uploads"
    EXPORT_PATH: str = "./storage/exports"
    TEMPLATE_PATH: str = "./storage/templates"
    MAX_UPLOAD_SIZE_MB: int = 100

    # LaTeX
    TEXLIVE_PATH: str = "/usr/local/texlive"

    # OCR
    OCR_ENGINE: str = "tesseract"

    # CORS
    CORS_ORIGINS: list = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]

    def ensure_directories(self) -> None:
        """Create storage directories if they don't exist."""
        for path_str in [self.STORAGE_PATH, self.UPLOAD_PATH, self.EXPORT_PATH, self.TEMPLATE_PATH]:
            Path(path_str).mkdir(parents=True, exist_ok=True)

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": True,
    }


settings = Settings()
