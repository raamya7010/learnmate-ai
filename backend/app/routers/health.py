from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.services.storage_service import storage_service

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    settings = get_settings()
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "database_type": "postgresql" if settings.is_postgres else "sqlite",
        "storage_backend": storage_service.backend_name,
        "max_pdf_size_mb": settings.MAX_PDF_SIZE_MB,
        "capabilities": {
            "gemini_configured": bool(settings.GEMINI_API_KEY),
            "primary_model": settings.GEMINI_PRIMARY_MODEL,
            "pyq_live_search": settings.GEMINI_SEARCH_GROUNDING_ENABLED or bool(settings.TAVILY_API_KEY),
            "youtube_api_configured": bool(settings.YOUTUBE_API_KEY),
        },
    }
