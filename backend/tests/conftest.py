import os
import sys
from pathlib import Path
import fitz
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# Ensure backend/ is importable and isolated test env is configured before app imports
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB_PATH = BACKEND_DIR / "test_learnmate.db"
TEST_STORAGE_DIR = BACKEND_DIR / "test_private_storage"

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["STORAGE_BACKEND"] = "local_private"
os.environ["LOCAL_PRIVATE_STORAGE_DIR"] = str(TEST_STORAGE_DIR)
os.environ["JWT_SECRET"] = "test-secret-key-for-pytest-suite"
os.environ["MAX_PDF_SIZE_MB"] = "2"  # Small 2 MB cap in test env to test oversize boundary cleanly

from app.database import init_db, engine  # noqa: E402
from app.main import app  # noqa: E402


def make_sample_pdf_bytes(num_pages: int = 4, include_table_hint: bool = True) -> bytes:
    doc = fitz.open()
    units = [
        ("UNIT I INTRODUCTION TO DBMS", "Database Management System stores structured data reliably."),
        ("1.1 Database Architecture", "Three-schema architecture: External, Conceptual, and Internal levels."),
        ("UNIT II RELATIONAL MODEL & SQL", "Relational model organizes data into tables (relations) and tuples."),
        ("2.1 Normalization", "1NF, 2NF, 3NF, and BCNF eliminate redundancy and update anomalies."),
    ]
    for i in range(num_pages):
        page = doc.new_page()
        heading, body = units[i % len(units)]
        page.insert_text((50, 70), f"{heading} (Page {i + 1})", fontsize=16)
        page.insert_text((50, 110), body * 3, fontsize=11)
        if include_table_hint and i == 1:
            page.insert_text((50, 200), "Level | Purpose | Example", fontsize=10)
            page.insert_text((50, 220), "External | User View | Student Portal", fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_test_db():
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()
    await init_db()
    yield
    await engine.dispose()
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()
    if TEST_STORAGE_DIR.exists():
        import shutil
        shutil.rmtree(TEST_STORAGE_DIR, ignore_errors=True)


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
