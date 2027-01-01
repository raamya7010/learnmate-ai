from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Document, LearningHistory, User
from app.schemas import PdfExportRequest
from app.services.pdf_export_service import build_formatted_pdf, sanitize_filename

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("")
async def list_history(
    feature_type: str | None = Query(default=None),
    document_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(LearningHistory).where(LearningHistory.user_id == current_user.id)
    if feature_type:
        stmt = stmt.where(LearningHistory.feature_type == feature_type)
    if document_id:
        stmt = stmt.where(LearningHistory.document_id == document_id)

    res = await db.execute(
        stmt.order_by(LearningHistory.updated_at.desc()).limit(limit)
    )
    rows = list(res.scalars().all())
    return [
        {
            "id": r.id,
            "document_id": r.document_id,
            "feature_type": r.feature_type,
            "title": r.title,
            "document_title": r.document_title,
            "subject_name": r.subject_name,
            "topic_name": r.topic_name,
            "question": r.question,
            "metadata": r.metadata_json or {},
            "created_at": r.created_at,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]


@router.get("/{history_id}")
async def get_history_detail(
    history_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(LearningHistory).where(
            LearningHistory.id == history_id, LearningHistory.user_id == current_user.id
        )
    )
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="History item not found.")

    return {
        "id": item.id,
        "document_id": item.document_id,
        "feature_type": item.feature_type,
        "title": item.title,
        "document_title": item.document_title,
        "subject_name": item.subject_name,
        "topic_name": item.topic_name,
        "question": item.question,
        "answer_markdown": item.answer_markdown,
        "metadata": item.metadata_json or {},
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


@router.delete("/{history_id}")
async def delete_history_item(
    history_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(LearningHistory).where(
            LearningHistory.id == history_id, LearningHistory.user_id == current_user.id
        )
    )
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="History item not found.")
    await db.delete(item)
    await db.commit()
    return {"message": "History item deleted."}


@router.get("/{history_id}/pdf")
async def download_history_pdf(
    history_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(LearningHistory).where(
            LearningHistory.id == history_id, LearningHistory.user_id == current_user.id
        )
    )
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="History item not found.")

    pdf_bytes = build_formatted_pdf(
        title=item.title,
        feature_type=item.feature_type,
        subject_name=item.subject_name or item.document_title,
        topic_name=item.topic_name,
        question=item.question,
        answer_markdown=item.answer_markdown,
        generated_at=item.updated_at or item.created_at,
        metadata=item.metadata_json or {},
    )
    filename = sanitize_filename(
        f"{item.subject_name or item.document_title}_{item.topic_name or item.title}"
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/export-pdf")
async def export_live_pdf(
    payload: PdfExportRequest,
    current_user: User = Depends(get_current_user),
):
    pdf_bytes = build_formatted_pdf(
        title=payload.title,
        feature_type=payload.feature_type,
        subject_name=payload.subject_name,
        topic_name=payload.topic_name,
        question=payload.question,
        answer_markdown=payload.answer_markdown,
        metadata=payload.metadata,
    )
    filename = sanitize_filename(
        f"{payload.subject_name or 'LearnMate'}_{payload.topic_name or payload.title}"
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )
