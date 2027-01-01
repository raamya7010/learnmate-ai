from fastapi import APIRouter, Depends, HTTPException, Query, Response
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
from app.services.history_service import save_learning_history
from app.services.pdf_export_service import sanitize_filename
from app.services.pyq_service import download_external_pyq_pdf, search_genuine_pyqs
from app.services.rag_service import (
    get_all_document_chunks_balanced,
    get_pages_chunks,
    retrieve_relevant_chunks,
)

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
    subject_name = "General"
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
        subject_name = doc.subject_name or doc.title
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

    hist = await save_learning_history(
        db,
        user_id=current_user.id,
        document_id=payload.document_id,
        feature_type="marks_answer",
        title=f"[{payload.marks}M] {payload.question}",
        document_title=doc_title or "",
        subject_name=subject_name,
        topic_name=payload.question[:120],
        question=payload.question,
        answer_markdown=answer,
        metadata={
            "marks": payload.marks,
            "style": payload.style,
            "language": payload.language,
            "cited_pages": cited_pages,
        },
    )
    return {
        "history_id": hist.id,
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
        .options(selectinload(Document.units).selectinload(DocumentUnit.topics))
        .where(Document.id == payload.document_id, Document.user_id == user.id)
    )
    doc = res.scalar_one_or_none()
    if not doc or doc.status != "ready":
        raise HTTPException(status_code=404, detail="Indexed document not found.")

    unit_title: str | None = None
    units_outline_lines: list[str] = []
    for u in sorted(doc.units, key=lambda x: x.unit_number):
        t_list = ", ".join(
            f"{t.title} (p.{t.page_start}-{t.page_end})"
            for t in sorted(u.topics, key=lambda x: x.order_index)
        )
        units_outline_lines.append(
            f"Unit {u.unit_number}: {u.title} (Pages {u.page_start}-{u.page_end}) -> Topics: {t_list}"
        )

    if payload.unit_id:
        u = next((x for x in doc.units if x.id == payload.unit_id), None)
        if not u:
            raise HTTPException(status_code=404, detail="Unit not found.")
        unit_title = f"Unit {u.unit_number}: {u.title}"
        chunks = await get_pages_chunks(db, doc.id, u.page_start, u.page_end, max_chars=30000)
        pdf_context = "\n\n".join(c.content for c in chunks)
    else:
        chunks = await get_all_document_chunks_balanced(db, doc.id, max_chars=36000)
        pdf_context = "\n\n".join(c.content for c in chunks)

    try:
        content = await generate_important_questions_and_revision(
            doc_title=doc.title,
            unit_title=unit_title,
            pdf_context=pdf_context,
            mode=mode,
            language=payload.language,
            units_outline="\n".join(units_outline_lines),
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    scope_label = unit_title or "Complete PDF"
    pretty_prefix = "Important Questions" if mode == "important_questions" else "Quick Revision Sheet"
    hist = await save_learning_history(
        db,
        user_id=user.id,
        document_id=doc.id,
        feature_type=mode,
        title=f"{pretty_prefix}: {doc.title} ({scope_label})",
        document_title=doc.title,
        subject_name=doc.subject_name or doc.title,
        topic_name=scope_label,
        answer_markdown=content,
        metadata={"language": payload.language, "scope": scope_label},
    )
    return {
        "document_id": doc.id,
        "history_id": hist.id,
        "scope": scope_label,
        "content": content,
    }


@router.post("/pyq-search")
async def pyq_search(
    payload: PyqSearchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    prof, _ = await _profile_summary(db, current_user)
    university = payload.university or (prof.university if prof else "")
    college = payload.college or (prof.college if prof else "")
    department = payload.department or (prof.department if prof else "")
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
        subject_code=payload.subject_code,
        university=university,
        college=college,
        department=department,
        regulation=regulation,
        semester=semester,
        exam_year=payload.exam_year,
        pdf_topics=pdf_topics,
    )


@router.get("/pyq-download")
async def download_pyq_pdf(
    url: str = Query(..., min_length=10),
    current_user: User = Depends(get_current_user),
):
    """Safely download a verified external PYQ PDF file."""
    try:
        data, fname = await download_external_pyq_pdf(url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not download PDF: {exc}")

    safe_name = sanitize_filename(fname.replace(".pdf", ""), fallback="university_pyq")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.post("/evaluate-answer")
async def evaluate_answer(
    payload: AnswerEvaluateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pdf_context = ""
    doc = None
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

    eval_md = (
        f"## Score Awarded: {score_awarded} / {fb.get('max_marks', payload.marks_allocated)}\n\n"
        f"**Verdict:** {fb.get('verdict', '')}\n\n"
        f"### Missing Concepts\n"
        + "\n".join(f"- {c}" for c in (fb.get("missing_concepts") or []))
        + "\n\n### Missed Keywords\n"
        + ", ".join(fb.get("missed_keywords") or [])
        + f"\n\n### Improved Model Answer\n{fb.get('improved_model_answer', '')}"
    )
    await save_learning_history(
        db=db,
        user_id=current_user.id,
        document_id=payload.document_id,
        feature_type="answer_evaluation",
        title=f"Evaluation: {(payload.topic_name or payload.question)[:120]}",
        document_title=doc.title if doc else "",
        subject_name=(doc.subject_name or doc.title) if doc else "",
        topic_name=payload.topic_name or payload.question[:120],
        question=payload.question,
        answer_markdown=eval_md,
        metadata={
            "score_awarded": score_awarded,
            "marks": payload.marks_allocated,
            "language": payload.language,
        },
    )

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
