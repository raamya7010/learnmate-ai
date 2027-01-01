from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import get_current_user
from app.models import (
    Document,
    DocumentTopic,
    DocumentUnit,
    Quiz,
    QuizAttempt,
    RevisionPlan,
    TopicProgress,
    User,
)
from app.schemas import (
    QuizGenerateRequest,
    QuizSubmitRequest,
    RevisionPlanRequest,
    RevisionPlanToggleRequest,
)
from app.services.ai_service import (
    AIServiceError,
    generate_quiz_questions,
    generate_revision_plan,
)
from app.services.history_service import (
    format_quiz_attempt_markdown,
    format_revision_plan_markdown,
)
from app.services.pdf_export_service import build_formatted_pdf, sanitize_filename
from app.services.rag_service import get_all_document_chunks_balanced, get_pages_chunks

router = APIRouter(prefix="/api/quizzes", tags=["quizzes-and-planner"])


@router.post("/generate")
async def create_quiz(
    payload: QuizGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.units).selectinload(DocumentUnit.topics))
        .where(Document.id == payload.document_id, Document.user_id == current_user.id)
    )
    doc = res.scalar_one_or_none()
    if not doc or doc.status != "ready":
        raise HTTPException(status_code=404, detail="Indexed document not found.")

    scope_title = doc.title
    if payload.topic_id:
        topic = next(
            (t for u in doc.units for t in u.topics if t.id == payload.topic_id), None
        )
        if not topic:
            raise HTTPException(status_code=404, detail="Topic not found.")
        scope_title = topic.title
        chunks = await get_pages_chunks(db, doc.id, topic.page_start, topic.page_end, max_chars=18000)
    elif payload.unit_id:
        unit = next((u for u in doc.units if u.id == payload.unit_id), None)
        if not unit:
            raise HTTPException(status_code=404, detail="Unit not found.")
        scope_title = f"Unit {unit.unit_number}: {unit.title}"
        chunks = await get_pages_chunks(db, doc.id, unit.page_start, unit.page_end, max_chars=24000)
    else:
        chunks = await get_all_document_chunks_balanced(db, doc.id, max_chars=30000)

    pdf_context = "\n\n".join(c.content for c in chunks)
    try:
        questions = await generate_quiz_questions(
            doc_title=doc.title,
            scope_title=scope_title,
            pdf_context=pdf_context,
            num_questions=payload.num_questions,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    if not questions:
        raise HTTPException(status_code=500, detail="Could not generate quiz questions.")

    quiz = Quiz(
        user_id=current_user.id,
        document_id=doc.id,
        unit_id=payload.unit_id,
        topic_id=payload.topic_id,
        title=f"Quiz: {scope_title}"[:250],
        language=payload.language,
        questions=questions,
    )
    db.add(quiz)
    await db.commit()
    await db.refresh(quiz)

    # Return quiz without leaking answers prematurely if preferred, or full structure for client
    safe_questions = [
        {
            "index": idx,
            "question": q["question"],
            "options": q["options"],
            "topic_tag": q.get("topic_tag", scope_title),
            "page_ref": q.get("page_ref", 1),
        }
        for idx, q in enumerate(questions)
    ]
    return {
        "id": quiz.id,
        "document_id": quiz.document_id,
        "title": quiz.title,
        "questions": safe_questions,
    }


@router.get("")
async def list_quizzes(
    document_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q_stmt = select(Quiz).where(Quiz.user_id == current_user.id)
    if document_id:
        q_stmt = q_stmt.where(Quiz.document_id == document_id)
    q_res = await db.execute(q_stmt.order_by(Quiz.created_at.desc()).limit(40))
    quizzes = list(q_res.scalars().all())
    quiz_map = {q.id: q for q in quizzes}

    # Fetch all user documents for document titles
    d_res = await db.execute(select(Document).where(Document.user_id == current_user.id))
    doc_map = {d.id: d for d in d_res.scalars().all()}

    a_stmt = (
        select(QuizAttempt)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .where(QuizAttempt.user_id == current_user.id)
    )
    if document_id:
        a_stmt = a_stmt.where(Quiz.document_id == document_id)
    a_res = await db.execute(a_stmt.order_by(QuizAttempt.created_at.desc()).limit(40))
    attempts = list(a_res.scalars().all())

    # Ensure quiz_map has quizzes for all attempts even if >40 quizzes exist
    missing_qids = [a.quiz_id for a in attempts if a.quiz_id not in quiz_map]
    if missing_qids:
        mq_res = await db.execute(select(Quiz).where(Quiz.id.in_(missing_qids)))
        for mq in mq_res.scalars().all():
            quiz_map[mq.id] = mq

    completed_quiz_ids = {a.quiz_id for a in attempts}
    return {
        "quizzes": [
            {
                "id": q.id,
                "document_id": q.document_id,
                "title": q.title,
                "question_count": len(q.questions or []),
                "completed": q.id in completed_quiz_ids,
                "created_at": q.created_at,
            }
            for q in quizzes
        ],
        "attempts": [
            {
                "id": a.id,
                "quiz_id": a.quiz_id,
                "quiz_title": quiz_map[a.quiz_id].title if a.quiz_id in quiz_map else "Quiz",
                "document_id": quiz_map[a.quiz_id].document_id if a.quiz_id in quiz_map else None,
                "document_title": (
                    doc_map[quiz_map[a.quiz_id].document_id].title
                    if a.quiz_id in quiz_map and quiz_map[a.quiz_id].document_id in doc_map
                    else ""
                ),
                "score": a.score,
                "total_questions": a.total_questions,
                "percentage": a.percentage,
                "weak_topics": a.weak_topics,
                "created_at": a.created_at,
            }
            for a in attempts
        ],
    }


@router.get("/attempts/{attempt_id}")
async def get_quiz_attempt_detail(
    attempt_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    a_res = await db.execute(
        select(QuizAttempt).where(
            QuizAttempt.id == attempt_id, QuizAttempt.user_id == current_user.id
        )
    )
    attempt = a_res.scalar_one_or_none()
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    q_res = await db.execute(select(Quiz).where(Quiz.id == attempt.quiz_id))
    quiz = q_res.scalar_one_or_none()
    return {
        "attempt_id": attempt.id,
        "quiz_id": attempt.quiz_id,
        "document_id": quiz.document_id if quiz else None,
        "title": quiz.title if quiz else "Quiz",
        "score": attempt.score,
        "total_questions": attempt.total_questions,
        "percentage": attempt.percentage,
        "weak_topics": attempt.weak_topics or [],
        "questions": quiz.questions if quiz else [],
        "answers": attempt.answers or {},
        "feedback": attempt.feedback or [],
        "created_at": attempt.created_at,
    }


@router.get("/attempts/{attempt_id}/pdf")
async def download_quiz_attempt_pdf(
    attempt_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    a_res = await db.execute(
        select(QuizAttempt).where(
            QuizAttempt.id == attempt_id, QuizAttempt.user_id == current_user.id
        )
    )
    attempt = a_res.scalar_one_or_none()
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    q_res = await db.execute(select(Quiz).where(Quiz.id == attempt.quiz_id))
    quiz = q_res.scalar_one_or_none()
    doc_title = ""
    subject_name = "Quiz"
    if quiz:
        d_res = await db.execute(select(Document).where(Document.id == quiz.document_id))
        doc = d_res.scalar_one_or_none()
        if doc:
            doc_title = doc.title
            subject_name = doc.subject_name or doc.title

    md = format_quiz_attempt_markdown(
        quiz.title if quiz else "Practice Quiz",
        quiz.questions if quiz else [],
        attempt,
    )
    pdf_bytes = build_formatted_pdf(
        title=quiz.title if quiz else "Practice Quiz Result",
        feature_type="practice_quiz",
        subject_name=subject_name,
        topic_name=doc_title or (quiz.title if quiz else ""),
        answer_markdown=md,
        generated_at=attempt.created_at,
        metadata={"score": f"{attempt.score}/{attempt.total_questions} ({attempt.percentage}%)"},
    )
    fname = sanitize_filename(f"{subject_name}_{quiz.title if quiz else 'quiz'}")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.delete("/attempts/{attempt_id}")
async def delete_quiz_attempt(
    attempt_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    a_res = await db.execute(
        select(QuizAttempt).where(
            QuizAttempt.id == attempt_id, QuizAttempt.user_id == current_user.id
        )
    )
    attempt = a_res.scalar_one_or_none()
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")
    await db.delete(attempt)
    await db.commit()
    return {"message": "Quiz history deleted."}


@router.get("/{quiz_id}")
async def get_quiz(
    quiz_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Quiz).where(Quiz.id == quiz_id, Quiz.user_id == current_user.id)
    )
    quiz = res.scalar_one_or_none()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return {
        "id": quiz.id,
        "document_id": quiz.document_id,
        "title": quiz.title,
        "questions": [
            {
                "index": idx,
                "question": q["question"],
                "options": q["options"],
                "topic_tag": q.get("topic_tag", ""),
                "page_ref": q.get("page_ref", 1),
            }
            for idx, q in enumerate(quiz.questions or [])
        ],
    }


@router.post("/{quiz_id}/submit")
async def submit_quiz(
    quiz_id: str,
    payload: QuizSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Quiz).where(Quiz.id == quiz_id, Quiz.user_id == current_user.id)
    )
    quiz = res.scalar_one_or_none()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    questions = quiz.questions or []
    score = 0
    feedback = []
    weak_topics: list[str] = []

    for idx, q in enumerate(questions):
        selected = payload.answers.get(str(idx), -1)
        correct = int(q.get("correct_index", 0))
        is_correct = selected == correct
        if is_correct:
            score += 1
        else:
            tag = q.get("topic_tag") or quiz.title
            if tag not in weak_topics:
                weak_topics.append(tag)
        feedback.append(
            {
                "index": idx,
                "question": q["question"],
                "selected_index": selected,
                "correct_index": correct,
                "is_correct": is_correct,
                "explanation": q.get("explanation", ""),
                "topic_tag": q.get("topic_tag", ""),
                "page_ref": q.get("page_ref", 1),
            }
        )

    total = len(questions)
    pct = round((score / total) * 100, 1) if total else 0.0

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=current_user.id,
        answers=payload.answers,
        score=score,
        total_questions=total,
        percentage=pct,
        weak_topics=weak_topics,
        feedback=feedback,
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)

    return {
        "attempt_id": attempt.id,
        "score": score,
        "total_questions": total,
        "percentage": pct,
        "weak_topics": weak_topics,
        "feedback": feedback,
    }


@router.post("/revision-plan")
async def create_revision_plan(
    payload: RevisionPlanRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.topics))
        .where(Document.id == payload.document_id, Document.user_id == current_user.id)
    )
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    try:
        exam_dt = datetime.strptime(payload.exam_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="exam_date must be YYYY-MM-DD.")

    days_remaining = max(1, min(30, (exam_dt - date.today()).days + 1))

    prog_res = await db.execute(
        select(TopicProgress).where(
            TopicProgress.user_id == current_user.id, TopicProgress.document_id == doc.id
        )
    )
    prog_map = {p.topic_id: p.status for p in prog_res.scalars().all()}

    topics_status = [
        {
            "title": t.title,
            "pages": f"{t.page_start}-{t.page_end}",
            "status": prog_map.get(t.id, "not_started"),
        }
        for t in sorted(doc.topics, key=lambda x: x.order_index)
    ]

    # Collect weak topics from quiz attempts
    q_res = await db.execute(
        select(QuizAttempt)
        .where(QuizAttempt.user_id == current_user.id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(10)
    )
    weak_topics: list[str] = []
    for a in q_res.scalars().all():
        for wt in a.weak_topics or []:
            if wt not in weak_topics:
                weak_topics.append(wt)

    try:
        plan_json = await generate_revision_plan(
            doc_title=doc.title,
            exam_date=payload.exam_date,
            days_remaining=days_remaining,
            hours_per_day=payload.hours_per_day,
            topics_status=topics_status,
            weak_topics=weak_topics,
            language=payload.language,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    plan = RevisionPlan(
        user_id=current_user.id,
        document_id=doc.id,
        exam_date=payload.exam_date,
        plan_json=plan_json,
        completed_items=[],
    )
    db.add(plan)
    await db.commit()
    await db.refresh(plan)

    return {
        "id": plan.id,
        "document_id": plan.document_id,
        "exam_date": plan.exam_date,
        "plan": plan.plan_json,
        "completed_items": plan.completed_items,
    }


@router.get("/revision-plans")
async def list_all_revision_plans(
    document_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(RevisionPlan).where(RevisionPlan.user_id == current_user.id)
    if document_id:
        stmt = stmt.where(RevisionPlan.document_id == document_id)
    res = await db.execute(stmt.order_by(RevisionPlan.created_at.desc()).limit(30))
    plans = list(res.scalars().all())

    d_res = await db.execute(select(Document).where(Document.user_id == current_user.id))
    doc_map = {d.id: d for d in d_res.scalars().all()}

    return [
        {
            "id": p.id,
            "document_id": p.document_id,
            "document_title": doc_map[p.document_id].title if p.document_id in doc_map else "Document",
            "subject_name": doc_map[p.document_id].subject_name if p.document_id in doc_map else "",
            "exam_date": p.exam_date,
            "plan": p.plan_json,
            "completed_items": p.completed_items or [],
            "created_at": p.created_at,
        }
        for p in plans
    ]


@router.get("/revision-plans/{document_id}")
async def get_revision_plans(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(RevisionPlan)
        .where(RevisionPlan.user_id == current_user.id, RevisionPlan.document_id == document_id)
        .order_by(RevisionPlan.created_at.desc())
        .limit(10)
    )
    plans = list(res.scalars().all())
    return [
        {
            "id": p.id,
            "document_id": p.document_id,
            "exam_date": p.exam_date,
            "plan": p.plan_json,
            "completed_items": p.completed_items or [],
            "created_at": p.created_at,
        }
        for p in plans
    ]


@router.get("/revision-plans/{plan_id}/pdf")
async def download_revision_plan_pdf(
    plan_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(RevisionPlan).where(
            RevisionPlan.id == plan_id, RevisionPlan.user_id == current_user.id
        )
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found.")

    d_res = await db.execute(select(Document).where(Document.id == plan.document_id))
    doc = d_res.scalar_one_or_none()
    doc_title = doc.title if doc else "Subject"
    subject_name = (doc.subject_name or doc.title) if doc else "Revision Plan"

    md = format_revision_plan_markdown(doc_title, plan.exam_date, plan.plan_json or {})
    pdf_bytes = build_formatted_pdf(
        title=f"Revision Plan ({plan.exam_date})",
        feature_type="revision_plan",
        subject_name=subject_name,
        topic_name=doc_title,
        answer_markdown=md,
        generated_at=plan.created_at,
    )
    fname = sanitize_filename(f"{subject_name}_revision_plan_{plan.exam_date}")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.delete("/revision-plans/{plan_id}")
async def delete_revision_plan(
    plan_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(RevisionPlan).where(
            RevisionPlan.id == plan_id, RevisionPlan.user_id == current_user.id
        )
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found.")
    await db.delete(plan)
    await db.commit()
    return {"message": "Revision plan deleted."}


@router.patch("/revision-plans/{plan_id}/toggle")
async def toggle_revision_item(
    plan_id: str,
    payload: RevisionPlanToggleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(RevisionPlan).where(
            RevisionPlan.id == plan_id, RevisionPlan.user_id == current_user.id
        )
    )
    plan = res.scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found.")

    items = list(plan.completed_items or [])
    if payload.item_id in items:
        items.remove(payload.item_id)
    else:
        items.append(payload.item_id)
    plan.completed_items = items
    await db.commit()
    return {"id": plan.id, "completed_items": plan.completed_items}
