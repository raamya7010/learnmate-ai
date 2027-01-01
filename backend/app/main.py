from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routers import (
    auth,
    chat,
    dashboard,
    documents,
    exam_prep,
    health,
    history,
    learning,
    profile,
    quizzes,
)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="LearnMate AI API",
    description="Generative AI-powered smart learning and semester exam preparation platform.",
    version="1.0.0",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in settings.FRONTEND_URL.split(",")
    if origin.strip()
]
if settings.APP_ENV == "development":
    allowed_origins.extend(["http://localhost:3000", "http://127.0.0.1:3000"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(allowed_origins)),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(documents.router)
app.include_router(learning.router)
app.include_router(chat.router)
app.include_router(exam_prep.router)
app.include_router(quizzes.router)
app.include_router(dashboard.router)
app.include_router(history.router)


@app.get("/")
async def root():
    return {
        "name": "LearnMate AI API",
        "tagline": "Upload Your PDF • Understand Every Topic • Prepare for Exams • Learn Smarter.",
        "docs": "/docs",
        "health": "/api/health",
    }
