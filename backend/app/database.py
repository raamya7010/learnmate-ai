from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _prepare_database_url_and_args(raw_url: str) -> tuple[str, dict]:
    """Normalize PostgreSQL URLs (e.g. Neon) for SQLAlchemy + asyncpg."""
    if raw_url.startswith("sqlite"):
        return raw_url, {"check_same_thread": False}

    url = raw_url
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    connect_args: dict = {}

    sslmode = query.pop("sslmode", [None])[0]
    query.pop("channel_binding", None)
    if sslmode in ("require", "verify-ca", "verify-full") or "neon.tech" in (parsed.hostname or ""):
        connect_args["ssl"] = "require"

    clean_query = urlencode(query, doseq=True)
    clean_url = urlunparse(parsed._replace(query=clean_query))
    return clean_url, connect_args


settings = get_settings()
db_url, db_connect_args = _prepare_database_url_and_args(settings.DATABASE_URL)

engine_kwargs: dict = {"echo": False, "pool_pre_ping": True}
if db_connect_args:
    engine_kwargs["connect_args"] = db_connect_args
if not db_url.startswith("sqlite"):
    engine_kwargs["pool_size"] = 5
    engine_kwargs["max_overflow"] = 10

engine = create_async_engine(db_url, **engine_kwargs)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db() -> None:
    """Create database tables and run idempotent non-destructive migrations."""
    from app import models  # noqa: F401

    async with engine.begin() as conn:
        if settings.is_postgres:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        if settings.is_postgres:
            # Ensure composite lookup indexes exist safely without touching existing data
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_learning_history_user_feature "
                    "ON learning_history (user_id, feature_type, updated_at DESC)"
                )
            )


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
