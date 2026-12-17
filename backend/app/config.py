from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_NAME: str = "LearnMate AI"
    JWT_SECRET: str = "dev-only-change-in-production-secret-key"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 10080  # 7 days
    FRONTEND_URL: str = "http://localhost:3000"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./learnmate_local.db"

    # Google Gemini API
    GEMINI_API_KEY: str = ""
    GEMINI_PRIMARY_MODEL: str = "gemini-4-hydrogen"
    GEMINI_FALLBACK_MODEL: str = "gemini-3.8-flash"
    GEMINI_LITE_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
    GEMINI_EMBEDDING_DIM: int = 768
    GEMINI_SEARCH_GROUNDING_ENABLED: bool = False

    # Private File Storage
    STORAGE_BACKEND: str = "local_private"  # "b2" or "local_private"
    LOCAL_PRIVATE_STORAGE_DIR: str = "./private_storage"
    MAX_PDF_SIZE_MB: int = 50

    # Backblaze B2 S3-compatible credentials
    B2_ENDPOINT_URL: str = ""
    B2_REGION: str = "us-west-004"
    B2_BUCKET_NAME: str = ""
    B2_KEY_ID: str = ""
    B2_APPLICATION_KEY: str = ""

    # Optional external free-tier integrations
    YOUTUBE_API_KEY: str = ""
    TAVILY_API_KEY: str = ""

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgres")

    @property
    def max_pdf_bytes(self) -> int:
        return self.MAX_PDF_SIZE_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
