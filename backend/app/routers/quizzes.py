from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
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
from app.services.rag_service import get_pages_chunks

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
        chunks = await get_pages_chunks(db, doc.id, unit.page_start, unit.page_end, max_chars=20000)
    else:
        chunks = await get_pages_chunks(db, doc.id, 1, min(doc.page_count, 50), max_chars=22000)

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
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    q_res = await db.execute(
        select(Quiz).where(Quiz.user_id == current_user.id).order_by(Quiz.created_at.desc()).limit(25)
    )
    quizzes = list(q_res.scalars().all())
    a_res = await db.execute(
        select(QuizAttempt)
        .where(QuizAttempt.user_id == current_user.id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(25)
    )
    attempts = list(a_res.scalars().all())
    return {
        "quizzes": [
            {
                "id": q.id,
                "document_id": q.document_id,
                "title": q.title,
                "question_count": len(q.questions or []),
                "created_at": q.created_at,
            }
            for q in quizzes
        ],
        "attempts": [
            {
                "id": a.id,
                "quiz_id": a.quiz_id,
                "score": a.score,
                "total_questions": a.total_questions,
                "percentage": a.percentage,
                "weak_topics": a.weak_topics,
                "created_at": a.created_at,
            }
            for a in attempts
        ],
    }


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
        .limit(5)
    )
    plans = list(res.scalars().all())
    return [
        {
            "id": p.id,
            "exam_date": p.exam_date,
            "plan": p.plan_json,
            "completed_items": p.completed_items or [],
            "created_at": p.created_at,
        }
        for p in plans
    ]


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
