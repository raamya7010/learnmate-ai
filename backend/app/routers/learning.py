import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Document, DocumentTopic, DocumentUnit, TopicProgress, User
from app.schemas import (
    FullSummaryRequest,
    RealWorldExampleRequest,
    TopicExplainRequest,
    TopicProgressUpdate,
    TopicSearchRequest,
)
from app.services.ai_service import (
    AIServiceError,
    generate_full_pdf_explanation,
    generate_real_world_examples,
    generate_topic_explanation,
    generate_topic_search_answer,
)
from app.services.history_service import save_learning_history
from app.services.pdf_processor import render_page_images
from app.services.rag_service import (
    get_all_document_chunks_balanced,
    get_pages_chunks,
    retrieve_relevant_chunks,
)
from app.services.youtube_service import recommend_youtube_videos

router = APIRouter(prefix="/api/learning", tags=["learning"])


async def _get_ready_doc(db: AsyncSession, doc_id: str, user_id: str) -> Document:
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.units).selectinload(DocumentUnit.topics))
        .where(Document.id == doc_id, Document.user_id == user_id)
    )
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.status != "ready":
        raise HTTPException(
            status_code=409,
            detail=f"Document is currently '{doc.status}'. Wait until indexing completes.",
        )
    return doc


@router.post("/{doc_id}/full-summary")
async def full_pdf_explanation(
    doc_id: str,
    payload: FullSummaryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_ready_doc(db, doc_id, current_user.id)
    is_default_lang = payload.language.lower() in ("auto", "english")

    if doc.full_summary_cache and is_default_lang and not payload.force_refresh:
        hist = await save_learning_history(
            db,
            user_id=current_user.id,
            document_id=doc.id,
            feature_type="full_summary",
            title=f"Full PDF Summary: {doc.title}",
            document_title=doc.title,
            subject_name=doc.subject_name or doc.title,
            topic_name="Complete PDF",
            answer_markdown=doc.full_summary_cache,
            metadata={"language": payload.language, "page_count": doc.page_count},
        )
        return {
            "document_id": doc.id,
            "history_id": hist.id,
            "content": doc.full_summary_cache,
            "cached": True,
        }

    units_lines = []
    for unit in sorted(doc.units, key=lambda u: u.unit_number):
        topic_titles = [
            f"{t.title} (pp. {t.page_start}-{t.page_end})"
            for t in sorted(unit.topics, key=lambda x: x.order_index)
        ]
        units_lines.append(
            f"Unit {unit.unit_number}: {unit.title} (Pages {unit.page_start}–{unit.page_end})\n  Topics: "
            + "; ".join(topic_titles)
        )

    balanced_chunks = await get_all_document_chunks_balanced(db, doc.id, max_chars=34000)
    excerpts_text = "\n\n".join(c.content for c in balanced_chunks)

    try:
        summary = await generate_full_pdf_explanation(
            doc_title=doc.title,
            subject_name=doc.subject_name,
            units_summary="\n".join(units_lines),
            representative_excerpts=excerpts_text,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    if is_default_lang:
        doc.full_summary_cache = summary
        await db.commit()

    hist = await save_learning_history(
        db,
        user_id=current_user.id,
        document_id=doc.id,
        feature_type="full_summary",
        title=f"Full PDF Summary: {doc.title}",
        document_title=doc.title,
        subject_name=doc.subject_name or doc.title,
        topic_name="Complete PDF",
        answer_markdown=summary,
        metadata={"language": payload.language, "page_count": doc.page_count},
    )
    return {
        "document_id": doc.id,
        "history_id": hist.id,
        "content": summary,
        "cached": False,
    }


@router.post("/{doc_id}/explain-topic")
async def explain_topic(
    doc_id: str,
    payload: TopicExplainRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_ready_doc(db, doc_id, current_user.id)
    t_res = await db.execute(
        select(DocumentTopic)
        .options(selectinload(DocumentTopic.unit))
        .where(DocumentTopic.id == payload.topic_id, DocumentTopic.document_id == doc.id)
    )
    topic = t_res.scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")

    # Track progress automatically as in_progress if not started
    prog_res = await db.execute(
        select(TopicProgress).where(
            TopicProgress.user_id == current_user.id, TopicProgress.topic_id == topic.id
        )
    )
    prog = prog_res.scalar_one_or_none()
    if not prog:
        prog = TopicProgress(
            user_id=current_user.id,
            document_id=doc.id,
            topic_id=topic.id,
            status="in_progress",
        )
        db.add(prog)
    elif prog.status == "not_started":
        prog.status = "in_progress"
    prog.last_studied_at = datetime.now(timezone.utc)
    await db.commit()

    is_default_lang = payload.language.lower() in ("auto", "english")
    if topic.cached_explanation and is_default_lang and not payload.force_refresh:
        hist = await save_learning_history(
            db,
            user_id=current_user.id,
            document_id=doc.id,
            feature_type="topic_deep_dive",
            title=topic.title,
            document_title=doc.title,
            subject_name=doc.subject_name or doc.title,
            topic_name=topic.title,
            answer_markdown=topic.cached_explanation,
            metadata={
                "topic_id": topic.id,
                "page_start": topic.page_start,
                "page_end": topic.page_end,
                "language": payload.language,
            },
        )
        return {
            "topic_id": topic.id,
            "history_id": hist.id,
            "title": topic.title,
            "page_start": topic.page_start,
            "page_end": topic.page_end,
            "content": topic.cached_explanation,
            "progress_status": prog.status,
            "cached": True,
        }

    chunks = await get_pages_chunks(
        db, doc.id, topic.page_start, topic.page_end, max_chars=26000
    )
    pdf_context = "\n\n".join(c.content for c in chunks)

    # On-demand multimodal vision for diagram or scanned pages within this topic
    flagged_pages = [
        pg
        for pg in range(topic.page_start, topic.page_end + 1)
        if pg in (doc.diagram_pages or []) or pg in (doc.scanned_pages or [])
    ]
    page_images: list[tuple[int, bytes]] = []
    if flagged_pages:
        try:
            page_images = await asyncio.to_thread(
                render_page_images, doc.storage_key, flagged_pages, 3
            )
        except Exception:
            page_images = []

    try:
        explanation = await generate_topic_explanation(
            doc_title=doc.title,
            unit_title=topic.unit.title if topic.unit else "",
            topic_title=topic.title,
            subtopics=topic.subtopics or [],
            page_start=topic.page_start,
            page_end=topic.page_end,
            pdf_context=pdf_context,
            page_images=page_images,
            include_examples=payload.include_examples,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    if is_default_lang:
        topic.cached_explanation = explanation
        await db.commit()

    hist = await save_learning_history(
        db,
        user_id=current_user.id,
        document_id=doc.id,
        feature_type="topic_deep_dive",
        title=topic.title,
        document_title=doc.title,
        subject_name=doc.subject_name or doc.title,
        topic_name=topic.title,
        answer_markdown=explanation,
        metadata={
            "topic_id": topic.id,
            "page_start": topic.page_start,
            "page_end": topic.page_end,
            "language": payload.language,
        },
    )
    return {
        "topic_id": topic.id,
        "history_id": hist.id,
        "title": topic.title,
        "page_start": topic.page_start,
        "page_end": topic.page_end,
        "visual_pages_analyzed": [pg for pg, _ in page_images],
        "content": explanation,
        "progress_status": prog.status,
        "cached": False,
    }


@router.get("/{doc_id}/next-topic")
async def get_next_topic(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_ready_doc(db, doc_id, current_user.id)
    prog_res = await db.execute(
        select(TopicProgress).where(
            TopicProgress.user_id == current_user.id, TopicProgress.document_id == doc.id
        )
    )
    prog_map = {p.topic_id: p.status for p in prog_res.scalars().all()}

    ordered_topics = sorted(
        [t for u in doc.units for t in u.topics], key=lambda x: x.order_index
    )
    for t in ordered_topics:
        if prog_map.get(t.id, "not_started") != "completed":
            return {
                "has_next": True,
                "topic_id": t.id,
                "title": t.title,
                "page_start": t.page_start,
                "page_end": t.page_end,
                "status": prog_map.get(t.id, "not_started"),
            }
    return {"has_next": False, "message": "All topics in this document are completed!"}


@router.patch("/topics/{topic_id}/progress")
async def update_topic_progress(
    topic_id: str,
    payload: TopicProgressUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    t_res = await db.execute(
        select(DocumentTopic)
        .join(Document, Document.id == DocumentTopic.document_id)
        .where(DocumentTopic.id == topic_id, Document.user_id == current_user.id)
    )
    topic = t_res.scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")

    prog_res = await db.execute(
        select(TopicProgress).where(
            TopicProgress.user_id == current_user.id, TopicProgress.topic_id == topic.id
        )
    )
    prog = prog_res.scalar_one_or_none()
    if not prog:
        prog = TopicProgress(
            user_id=current_user.id,
            document_id=topic.document_id,
            topic_id=topic.id,
            status=payload.status,
            notes=payload.notes,
        )
        db.add(prog)
    else:
        prog.status = payload.status
        if payload.notes is not None:
            prog.notes = payload.notes
        prog.last_studied_at = datetime.now(timezone.utc)

    await db.commit()
    return {"topic_id": topic.id, "status": prog.status}


@router.post("/{doc_id}/search-topic")
async def search_individual_topic(
    doc_id: str,
    payload: TopicSearchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_ready_doc(db, doc_id, current_user.id)
    chunks = await retrieve_relevant_chunks(db, doc.id, payload.query, top_k=8)
    if not chunks:
        raise HTTPException(status_code=404, detail="No indexed content available for this PDF.")

    pages_hit = sorted({c.page_number for c in chunks})
    visual_pages = [pg for pg in pages_hit if pg in (doc.diagram_pages or []) or pg in (doc.scanned_pages or [])]
    page_images: list[tuple[int, bytes]] = []
    if visual_pages:
        try:
            page_images = await asyncio.to_thread(
                render_page_images, doc.storage_key, visual_pages, 2
            )
        except Exception:
            page_images = []

    context = "\n\n".join(c.content for c in chunks)
    try:
        answer = await generate_topic_search_answer(
            doc_title=doc.title,
            query=payload.query,
            retrieved_context=context,
            page_images=page_images,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    hist = await save_learning_history(
        db,
        user_id=current_user.id,
        document_id=doc.id,
        feature_type="topic_search",
        title=f"Topic Search: {payload.query}",
        document_title=doc.title,
        subject_name=doc.subject_name or doc.title,
        topic_name=payload.query,
        question=payload.query,
        answer_markdown=answer,
        metadata={"cited_pages": pages_hit, "language": payload.language},
    )
    return {"query": payload.query, "cited_pages": pages_hit, "history_id": hist.id, "content": answer}


@router.post("/real-world-examples")
async def real_world_examples(
    payload: RealWorldExampleRequest,
    document_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pdf_context = ""
    doc_obj: Document | None = None
    if document_id:
        res = await db.execute(
            select(Document).where(
                Document.id == document_id, Document.user_id == current_user.id, Document.status == "ready"
            )
        )
        doc_obj = res.scalar_one_or_none()
        if doc_obj:
            chunks = await retrieve_relevant_chunks(db, doc_obj.id, payload.topic, top_k=4)
            pdf_context = "\n\n".join(c.content for c in chunks)

    try:
        content = await generate_real_world_examples(
            topic=payload.topic,
            domain=payload.domain,
            pdf_context=pdf_context,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    hist = await save_learning_history(
        db,
        user_id=current_user.id,
        document_id=doc_obj.id if doc_obj else None,
        feature_type="real_world_examples",
        title=f"Real-World Example: {payload.topic}",
        document_title=doc_obj.title if doc_obj else "",
        subject_name=(doc_obj.subject_name or doc_obj.title) if doc_obj else "General",
        topic_name=payload.topic,
        question=f"{payload.topic} ({payload.domain})",
        answer_markdown=content,
        metadata={"domain": payload.domain, "language": payload.language},
    )
    return {"topic": payload.topic, "domain": payload.domain, "history_id": hist.id, "content": content}


@router.get("/youtube")
async def get_youtube_recommendations(
    subject: str = Query(default=""),
    topic: str = Query(..., min_length=2),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await recommend_youtube_videos(db, subject=subject, topic=topic)
