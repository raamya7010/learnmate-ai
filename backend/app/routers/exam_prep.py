from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import get_current_user
from app.models import AnswerEvaluation, Document, DocumentUnit, StudentProfile, User
from app.schemas import (
    AnswerEvaluateRequest,
    DynamicExamAnswerRequest,
    ImportantQuestionsRequest,
    PyqSearchRequest,
)
from app.services.ai_service import (
    AIServiceError,
    evaluate_student_answer,
    generate_dynamic_marks_answer,
    generate_important_questions_and_revision,
)
from app.services.pyq_service import search_genuine_pyqs
from app.services.rag_service import get_pages_chunks, retrieve_relevant_chunks

router = APIRouter(prefix="/api/exam", tags=["exam-prep"])


async def _profile_summary(db: AsyncSession, user: User) -> tuple[StudentProfile | None, str]:
    res = await db.execute(select(StudentProfile).where(StudentProfile.user_id == user.id))
    prof = res.scalar_one_or_none()
    if not prof:
        return None, user.full_name
    summary = ", ".join(
        part
        for part in [
            prof.university,
            prof.college,
            prof.department,
            prof.course,
            f"Reg {prof.regulation}" if prof.regulation else "",
            f"Sem {prof.semester}" if prof.semester else "",
        ]
        if part
    )
    return prof, summary


@router.post("/dynamic-answer")
async def dynamic_marks_answer(
    payload: DynamicExamAnswerRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _, profile_summary = await _profile_summary(db, current_user)
    doc_title: str | None = None
    pdf_context = ""
    cited_pages: list[int] = []

    if payload.document_id:
        res = await db.execute(
            select(Document).where(
                Document.id == payload.document_id, Document.user_id == current_user.id
            )
        )
        doc = res.scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        doc_title = doc.title
        if doc.status == "ready":
            chunks = await retrieve_relevant_chunks(db, doc.id, payload.question, top_k=8)
            pdf_context = "\n\n".join(c.content for c in chunks)
            cited_pages = sorted({c.page_number for c in chunks})

    try:
        answer = await generate_dynamic_marks_answer(
            question=payload.question,
            marks=payload.marks,
            style=payload.style,
            pdf_context=pdf_context,
            doc_title=doc_title,
            profile_summary=profile_summary,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return {
        "question": payload.question,
        "marks": payload.marks,
        "cited_pages": cited_pages,
        "content": answer,
    }


@router.post("/important-questions")
async def important_questions(
    payload: ImportantQuestionsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _generate_exam_sheet(db, current_user, payload, mode="important_questions")


@router.post("/quick-revision")
async def quick_revision(
    payload: ImportantQuestionsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _generate_exam_sheet(db, current_user, payload, mode="quick_revision")


async def _generate_exam_sheet(
    db: AsyncSession, user: User, payload: ImportantQuestionsRequest, mode: str
):
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.units))
        .where(Document.id == payload.document_id, Document.user_id == user.id)
    )
    doc = res.scalar_one_or_none()
    if not doc or doc.status != "ready":
        raise HTTPException(status_code=404, detail="Indexed document not found.")

    unit_title: str | None = None
    if payload.unit_id:
        u = next((x for x in doc.units if x.id == payload.unit_id), None)
        if not u:
            raise HTTPException(status_code=404, detail="Unit not found.")
        unit_title = f"Unit {u.unit_number}: {u.title}"
        chunks = await get_pages_chunks(db, doc.id, u.page_start, u.page_end, max_chars=24000)
        pdf_context = "\n\n".join(c.content for c in chunks)
    else:
        excerpts = []
        for u in sorted(doc.units, key=lambda x: x.unit_number):
            u_chunks = await get_pages_chunks(db, doc.id, u.page_start, u.page_end, max_chars=4500)
            excerpts.append(
                f"=== Unit {u.unit_number}: {u.title} ===\n"
                + "\n".join(c.content[:1100] for c in u_chunks[:4])
            )
        pdf_context = "\n\n".join(excerpts)[:28000]

    try:
        content = await generate_important_questions_and_revision(
            doc_title=doc.title,
            unit_title=unit_title,
            pdf_context=pdf_context,
            mode=mode,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return {"document_id": doc.id, "scope": unit_title or "Complete PDF", "content": content}


@router.post("/pyq-search")
async def pyq_search(
    payload: PyqSearchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    prof, _ = await _profile_summary(db, current_user)
    university = payload.university or (prof.university if prof else "")
    regulation = payload.regulation or (prof.regulation if prof else "")
    semester = payload.semester or (prof.semester if prof else "")

    pdf_topics: list[str] = []
    if payload.document_id:
        res = await db.execute(
            select(Document)
            .options(selectinload(Document.topics))
            .where(Document.id == payload.document_id, Document.user_id == current_user.id)
        )
        doc = res.scalar_one_or_none()
        if doc:
            pdf_topics = [t.title for t in doc.topics]

    return await search_genuine_pyqs(
        db=db,
        subject=payload.subject,
        university=university,
        regulation=regulation,
        semester=semester,
        pdf_topics=pdf_topics,
    )


@router.post("/evaluate-answer")
async def evaluate_answer(
    payload: AnswerEvaluateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pdf_context = ""
    if payload.document_id:
        res = await db.execute(
            select(Document).where(
                Document.id == payload.document_id, Document.user_id == current_user.id
            )
        )
        doc = res.scalar_one_or_none()
        if doc and doc.status == "ready":
            chunks = await retrieve_relevant_chunks(db, doc.id, payload.question, top_k=6)
            pdf_context = "\n\n".join(c.content for c in chunks)

    try:
        fb = await evaluate_student_answer(
            question=payload.question,
            marks_allocated=payload.marks_allocated,
            student_answer=payload.student_answer,
            pdf_context=pdf_context,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    score_awarded = float(fb.get("score_awarded", 0.0))
    record = AnswerEvaluation(
        user_id=current_user.id,
        document_id=payload.document_id,
        topic_name=payload.topic_name or payload.question[:120],
        question=payload.question,
        marks_allocated=payload.marks_allocated,
        student_answer=payload.student_answer,
        score_awarded=score_awarded,
        feedback_json=fb,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    return {"id": record.id, "score_awarded": score_awarded, "feedback": fb}


@router.get("/evaluations")
async def list_evaluations(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(
        select(AnswerEvaluation)
        .where(AnswerEvaluation.user_id == current_user.id)
        .order_by(AnswerEvaluation.created_at.desc())
        .limit(20)
    )
    rows = list(res.scalars().all())
    return [
        {
            "id": r.id,
            "topic_name": r.topic_name,
            "question": r.question,
            "marks_allocated": r.marks_allocated,
            "score_awarded": r.score_awarded,
            "feedback": r.feedback_json,
            "created_at": r.created_at,
        }
        for r in rows
    ]
