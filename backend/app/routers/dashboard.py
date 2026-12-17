from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import get_current_user
from app.models import (
    AnswerEvaluation,
    Document,
    DocumentTopic,
    QuizAttempt,
    TopicProgress,
    User,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
async def get_dashboard(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    docs_res = await db.execute(
        select(Document)
        .options(selectinload(Document.topics))
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    )
    docs = list(docs_res.scalars().all())

    prog_res = await db.execute(
        select(TopicProgress).where(TopicProgress.user_id == current_user.id)
    )
    progress_rows = list(prog_res.scalars().all())
    prog_by_topic = {p.topic_id: p for p in progress_rows}

    total_topics = 0
    completed_topics = 0
    in_progress_topics = 0
    continue_learning = None

    subject_summaries = []
    for d in docs:
        d_total = len(d.topics)
        d_comp = 0
        next_topic = None
        for t in sorted(d.topics, key=lambda x: x.order_index):
            st = prog_by_topic.get(t.id).status if t.id in prog_by_topic else "not_started"
            if st == "completed":
                d_comp += 1
            elif st == "in_progress":
                in_progress_topics += 1
                if not next_topic:
                    next_topic = t
            elif not next_topic:
                next_topic = t

        total_topics += d_total
        completed_topics += d_comp
        if not continue_learning and d.status == "ready" and next_topic:
            continue_learning = {
                "document_id": d.id,
                "document_title": d.title,
                "topic_id": next_topic.id,
                "topic_title": next_topic.title,
                "page_start": next_topic.page_start,
                "page_end": next_topic.page_end,
            }

        subject_summaries.append(
            {
                "document_id": d.id,
                "title": d.title,
                "subject_name": d.subject_name,
                "status": d.status,
                "page_count": d.page_count,
                "total_topics": d_total,
                "completed_topics": d_comp,
                "progress_pct": round((d_comp / d_total) * 100, 1) if d_total else 0.0,
            }
        )

    quiz_res = await db.execute(
        select(QuizAttempt)
        .where(QuizAttempt.user_id == current_user.id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(15)
    )
    attempts = list(quiz_res.scalars().all())
    avg_quiz_score = (
        round(sum(a.percentage for a in attempts) / len(attempts), 1) if attempts else 0.0
    )

    weak_counter: dict[str, int] = {}
    for a in attempts:
        for wt in a.weak_topics or []:
            weak_counter[wt] = weak_counter.get(wt, 0) + 1

    eval_res = await db.execute(
        select(AnswerEvaluation)
        .where(AnswerEvaluation.user_id == current_user.id)
        .order_by(AnswerEvaluation.created_at.desc())
        .limit(10)
    )
    evaluations = list(eval_res.scalars().all())
    for ev in evaluations:
        if ev.marks_allocated and (ev.score_awarded / ev.marks_allocated) < 0.65 and ev.topic_name:
            weak_counter[ev.topic_name] = weak_counter.get(ev.topic_name, 0) + 1

    weak_topics = [
        {"topic": k, "occurrences": v}
        for k, v in sorted(weak_counter.items(), key=lambda x: x[1], reverse=True)
    ]

    overall_pct = round((completed_topics / total_topics) * 100, 1) if total_topics else 0.0

    return {
        "total_documents": len(docs),
        "total_topics": total_topics,
        "completed_topics": completed_topics,
        "in_progress_topics": in_progress_topics,
        "overall_progress_pct": overall_pct,
        "quizzes_taken": len(attempts),
        "average_quiz_score": avg_quiz_score,
        "weak_topics": weak_topics[:8],
        "continue_learning": continue_learning,
        "subjects": subject_summaries,
        "recent_quizzes": [
            {
                "id": a.id,
                "quiz_id": a.quiz_id,
                "score": a.score,
                "total_questions": a.total_questions,
                "percentage": a.percentage,
                "created_at": a.created_at,
            }
            for a in attempts[:5]
        ],
    }
