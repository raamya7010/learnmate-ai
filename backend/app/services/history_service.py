import hashlib
import html
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LearningHistory


def _compute_hash(
    user_id: str,
    document_id: str | None,
    feature_type: str,
    title: str,
    question: str | None,
    answer_markdown: str,
) -> str:
    raw = "|".join(
        [
            user_id,
            document_id or "",
            feature_type,
            title.strip().lower(),
            (question or "").strip().lower(),
            answer_markdown.strip()[:1200],
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def save_learning_history(
    db: AsyncSession,
    *,
    user_id: str,
    document_id: str | None,
    feature_type: str,
    title: str,
    document_title: str = "",
    subject_name: str = "",
    topic_name: str = "",
    question: str | None = None,
    answer_markdown: str,
    metadata: dict[str, Any] | None = None,
) -> LearningHistory:
    """Save a generated AI output into LearningHistory with automatic deduplication."""
    clean_title = html.unescape(title).strip()[:340] or feature_type.replace("_", " ").title()
    clean_doc_title = html.unescape(document_title).strip()[:250]
    clean_subject = html.unescape(subject_name).strip()[:195]
    clean_topic = html.unescape(topic_name).strip()[:295]
    c_hash = _compute_hash(
        user_id, document_id, feature_type, clean_title, question, answer_markdown
    )

    existing_res = await db.execute(
        select(LearningHistory).where(
            LearningHistory.user_id == user_id,
            LearningHistory.feature_type == feature_type,
            LearningHistory.content_hash == c_hash,
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing:
        existing.updated_at = datetime.now(timezone.utc)
        if metadata:
            existing.metadata_json = {**(existing.metadata_json or {}), **metadata}
        await db.commit()
        await db.refresh(existing)
        return existing

    record = LearningHistory(
        user_id=user_id,
        document_id=document_id,
        feature_type=feature_type,
        title=clean_title,
        document_title=clean_doc_title,
        subject_name=clean_subject,
        topic_name=clean_topic,
        question=question,
        answer_markdown=answer_markdown,
        metadata_json=metadata or {},
        content_hash=c_hash,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


def format_quiz_attempt_markdown(quiz_title: str, questions: list[dict], attempt: Any) -> str:
    """Format a completed QuizAttempt into complete readable Markdown for history & PDF export."""
    lines = [
        f"# {quiz_title}",
        "",
        f"**Score:** {attempt.score} / {attempt.total_questions} ({attempt.percentage}%)",
    ]
    if attempt.weak_topics:
        lines.append(f"**Weak Topics Flagged:** {', '.join(attempt.weak_topics)}")
    lines.append("")
    lines.append("---")
    lines.append("")

    fb_map = {f.get("index"): f for f in (attempt.feedback or [])}
    for idx, q in enumerate(questions or []):
        fb = fb_map.get(idx, {})
        opts = q.get("options", [])
        selected = fb.get("selected_index", -1)
        correct = int(q.get("correct_index", fb.get("correct_index", 0)))
        status_label = "Correct" if fb.get("is_correct") else "Incorrect"

        lines.append(f"### Q{idx + 1}. {q.get('question', '')} ({status_label})")
        for o_idx, opt in enumerate(opts):
            markers = []
            if o_idx == correct:
                markers.append("Correct Answer")
            if o_idx == selected:
                markers.append("Your Answer")
            suffix = f" *[{', '.join(markers)}]*" if markers else ""
            lines.append(f"- {chr(65 + o_idx)}. {opt}{suffix}")
        if fb.get("explanation") or q.get("explanation"):
            lines.append(f"\n**Explanation:** {fb.get('explanation') or q.get('explanation')}")
        lines.append("")

    return "\n".join(lines)


def format_revision_plan_markdown(doc_title: str, exam_date: str, plan_json: dict) -> str:
    """Format a RevisionPlan into clean, complete Markdown without HTML entities."""
    strategy = html.unescape(str(plan_json.get("strategy_summary", "")))
    weak = [html.unescape(str(w)) for w in (plan_json.get("priority_weak_topics") or [])]
    lines = [
        f"# Last-Minute Revision Plan — {doc_title}",
        f"**Target Exam Date:** {exam_date}",
        "",
        f"## Strategy Summary",
        strategy,
        "",
    ]
    if weak:
        lines.append(f"**Priority Weak Topics:** {', '.join(weak)}")
        lines.append("")

    for day in plan_json.get("days") or []:
        date_label = html.unescape(str(day.get("date_label", f"Day {day.get('day_number', 1)}")))
        focus = html.unescape(str(day.get("focus", "")))
        lines.append(f"## {date_label}: {focus}")
        for task in day.get("tasks") or []:
            t_title = html.unescape(str(task.get("title", "")))
            mins = task.get("duration_mins", 45)
            pages = html.unescape(str(task.get("pages", "")))
            prio = html.unescape(str(task.get("priority", "medium")))
            lines.append(f"- **{t_title}** — {mins} min (Priority: {prio}, Pages: {pages})")
        lines.append("")

    return "\n".join(lines)
