import asyncio
import re
import numpy as np
from google import genai
from google.genai import types
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import DocumentChunk

settings = get_settings()


def _get_genai_client() -> genai.Client | None:
    if not settings.GEMINI_API_KEY:
        return None
    return genai.Client(
        api_key=settings.GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=30_000),
    )


async def embed_texts(texts: list[str], batch_size: int = 16) -> list[list[float] | None]:
    """Generate Gemini embeddings in paced batches with retry/backoff."""
    client = _get_genai_client()
    if client is None or not texts:
        return [None] * len(texts)

    results: list[list[float] | None] = []
    for i in range(0, len(texts), batch_size):
        batch = [t[:6000] if t else " " for t in texts[i : i + batch_size]]
        embedded_batch: list[list[float] | None] | None = None

        for attempt in range(3):
            try:
                def _call():
                    return client.models.embed_content(
                        model=settings.GEMINI_EMBEDDING_MODEL,
                        contents=batch,
                        config=types.EmbedContentConfig(
                            output_dimensionality=settings.GEMINI_EMBEDDING_DIM
                        ),
                    )

                resp = await asyncio.to_thread(_call)
                embedded_batch = [list(emb.values) for emb in resp.embeddings]
                break
            except Exception:
                await asyncio.sleep(1.5 * (2**attempt))

        if embedded_batch is None:
            results.extend([None] * len(batch))
        else:
            results.extend(embedded_batch)

        if i + batch_size < len(texts):
            await asyncio.sleep(0.25)

    return results


def _keyword_score(query: str, text: str) -> float:
    q_words = set(re.findall(r"[a-zA-Z0-9]{3,}", query.lower()))
    if not q_words:
        return 0.0
    t_lower = text.lower()
    hits = sum(1 for w in q_words if w in t_lower)
    return hits / len(q_words)


async def retrieve_relevant_chunks(
    db: AsyncSession,
    document_id: str,
    query: str,
    top_k: int = 8,
    unit_id: str | None = None,
    topic_id: str | None = None,
) -> list[DocumentChunk]:
    """Hybrid semantic + keyword retrieval across pgvector (Postgres) or cosine numpy (SQLite)."""
    query_vecs = await embed_texts([query])
    query_vec = query_vecs[0]

    stmt = select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    if unit_id:
        stmt = stmt.where(DocumentChunk.unit_id == unit_id)
    if topic_id:
        stmt = stmt.where(DocumentChunk.topic_id == topic_id)

    if settings.is_postgres and query_vec is not None:
        # Retrieve top candidates by pgvector cosine distance then re-rank with keyword overlap
        vec_stmt = stmt.order_by(DocumentChunk.embedding.cosine_distance(query_vec)).limit(
            max(top_k * 2, 16)
        )
        res = await db.execute(vec_stmt)
        candidates = list(res.scalars().all())
        if candidates:
            scored = []
            q_np = np.array(query_vec, dtype=np.float32)
            q_norm = np.linalg.norm(q_np) + 1e-9
            for ch in candidates:
                sim = 0.0
                if ch.embedding is not None:
                    c_np = np.array(ch.embedding, dtype=np.float32)
                    sim = float(np.dot(q_np, c_np) / (q_norm * (np.linalg.norm(c_np) + 1e-9)))
                kw = _keyword_score(query, ch.content)
                scored.append((0.72 * sim + 0.28 * kw, ch))
            scored.sort(key=lambda x: x[0], reverse=True)
            return [c for _, c in scored[:top_k]]

    # SQLite fallback or when embeddings are unavailable
    res = await db.execute(stmt)
    all_chunks = list(res.scalars().all())
    if not all_chunks:
        return []

    scored_all: list[tuple[float, DocumentChunk]] = []
    q_np = np.array(query_vec, dtype=np.float32) if query_vec is not None else None
    q_norm = (np.linalg.norm(q_np) + 1e-9) if q_np is not None else 1.0

    for ch in all_chunks:
        sim = 0.0
        if q_np is not None and ch.embedding is not None:
            c_np = np.array(ch.embedding, dtype=np.float32)
            sim = float(np.dot(q_np, c_np) / (q_norm * (np.linalg.norm(c_np) + 1e-9)))
        kw = _keyword_score(query, ch.content)
        score = (0.7 * sim + 0.3 * kw) if q_np is not None else kw
        scored_all.append((score, ch))

    scored_all.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored_all[:top_k]]


async def get_pages_chunks(
    db: AsyncSession,
    document_id: str,
    page_start: int,
    page_end: int,
    max_chars: int = 28000,
) -> list[DocumentChunk]:
    """Retrieve chunks across [page_start..page_end] evenly across every page so page 1 never starves later pages."""
    stmt = (
        select(DocumentChunk)
        .where(
            DocumentChunk.document_id == document_id,
            DocumentChunk.page_number >= page_start,
            DocumentChunk.page_number <= page_end,
        )
        .order_by(DocumentChunk.page_number, DocumentChunk.chunk_index)
    )
    res = await db.execute(stmt)
    chunks = list(res.scalars().all())
    if not chunks:
        return []

    total_len = sum(len(c.content) for c in chunks)
    if total_len <= max_chars:
        return chunks

    # Distribute budget evenly per page across all pages in the range
    by_page: dict[int, list[DocumentChunk]] = {}
    for ch in chunks:
        by_page.setdefault(ch.page_number, []).append(ch)

    num_pages = max(1, len(by_page))
    per_page_budget = max(500, max_chars // num_pages)
    selected: list[DocumentChunk] = []
    running_total = 0

    for pg in sorted(by_page.keys()):
        pg_used = 0
        for ch in by_page[pg]:
            if running_total >= max_chars:
                break
            if pg_used >= per_page_budget and pg_used > 0:
                break
            selected.append(ch)
            pg_used += len(ch.content)
            running_total += len(ch.content)

    return selected


async def get_all_document_chunks_balanced(
    db: AsyncSession,
    document_id: str,
    max_chars: int = 36000,
) -> list[DocumentChunk]:
    """Fetch balanced chunks covering every page of the entire uploaded PDF."""
    stmt = (
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.page_number, DocumentChunk.chunk_index)
    )
    res = await db.execute(stmt)
    chunks = list(res.scalars().all())
    if not chunks:
        return []

    total_len = sum(len(c.content) for c in chunks)
    if total_len <= max_chars:
        return chunks

    by_page: dict[int, list[DocumentChunk]] = {}
    for ch in chunks:
        by_page.setdefault(ch.page_number, []).append(ch)

    per_page_budget = max(400, max_chars // max(1, len(by_page)))
    selected: list[DocumentChunk] = []
    running_total = 0

    for pg in sorted(by_page.keys()):
        pg_used = 0
        for ch in by_page[pg]:
            if running_total >= max_chars:
                break
            if pg_used >= per_page_budget and pg_used > 0:
                break
            selected.append(ch)
            pg_used += len(ch.content)
            running_total += len(ch.content)

    return selected
