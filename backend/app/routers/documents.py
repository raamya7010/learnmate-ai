import re
import uuid
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import Document, DocumentTopic, DocumentUnit, TopicProgress, User
from app.schemas import (
    CompletePresignedUploadRequest,
    DocumentDetailOut,
    DocumentOut,
    PresignUploadRequest,
    TopicCreateRequest,
    TopicOut,
    TopicUpdateRequest,
    UnitCreateRequest,
    UnitOut,
    UnitUpdateRequest,
)
from app.services.pdf_processor import process_document_pipeline
from app.services.storage_service import storage_service

router = APIRouter(prefix="/api/documents", tags=["documents"])
settings = get_settings()


async def _get_owned_doc(db: AsyncSession, doc_id: str, user_id: str) -> Document:
    res = await db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == user_id)
    )
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return doc


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.topics))
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    )
    docs = list(res.scalars().all())

    prog_res = await db.execute(
        select(TopicProgress).where(
            TopicProgress.user_id == current_user.id, TopicProgress.status == "completed"
        )
    )
    completed_ids = {p.topic_id for p in prog_res.scalars().all()}

    out: list[DocumentOut] = []
    for d in docs:
        total_t = len(d.topics)
        comp_t = sum(1 for t in d.topics if t.id in completed_ids)
        item = DocumentOut.model_validate(d)
        item.total_topics = total_t
        item.completed_topics = comp_t
        out.append(item)
    return out


@router.post("/presign-upload")
async def presign_upload(
    payload: PresignUploadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not payload.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    if payload.file_size_bytes > settings.max_pdf_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF exceeds maximum allowed size of {settings.MAX_PDF_SIZE_MB} MB.",
        )

    doc_id = str(uuid.uuid4())
    storage_key = storage_service.build_key(current_user.id, doc_id)
    presigned_url = storage_service.generate_presigned_put_url(storage_key, expires_in=180)

    doc = Document(
        id=doc_id,
        user_id=current_user.id,
        title=payload.title.strip(),
        subject_name=payload.subject_name.strip(),
        original_filename=payload.filename,
        file_size_bytes=payload.file_size_bytes,
        storage_backend=storage_service.backend_name,
        storage_key=storage_key,
        status="pending",
    )
    db.add(doc)
    await db.commit()

    return {
        "document_id": doc.id,
        "storage_backend": storage_service.backend_name,
        "presigned_put_url": presigned_url,
        "max_pdf_size_mb": settings.MAX_PDF_SIZE_MB,
    }


@router.post("/complete-upload", response_model=DocumentOut)
async def complete_presigned_upload(
    payload: CompletePresignedUploadRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_owned_doc(db, payload.document_id, current_user.id)
    try:
        actual_size = storage_service.get_object_size(doc.storage_key)
    except Exception:
        raise HTTPException(status_code=400, detail="Uploaded PDF was not found in private storage.")

    if actual_size > settings.max_pdf_bytes:
        storage_service.delete_object(doc.storage_key)
        await db.delete(doc)
        await db.commit()
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded PDF exceeds {settings.MAX_PDF_SIZE_MB} MB limit.",
        )

    doc.file_size_bytes = actual_size
    doc.status = "indexing"
    await db.commit()
    background_tasks.add_task(process_document_pipeline, doc.id)
    return DocumentOut.model_validate(doc)


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def direct_upload_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(""),
    subject_name: str = Form(""),
    sync_index: bool = Form(False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filename = file.filename or "document.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only .pdf files are supported.")

    data = await file.read()
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > settings.max_pdf_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF exceeds maximum allowed size of {settings.MAX_PDF_SIZE_MB} MB.",
        )
    if not data[:8].startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Invalid PDF file signature.")

    doc_id = str(uuid.uuid4())
    storage_key = storage_service.build_key(current_user.id, doc_id)
    storage_service.save_bytes(storage_key, data)

    clean_title = title.strip() or re.sub(r"\.pdf$", "", filename, flags=re.IGNORECASE)
    doc = Document(
        id=doc_id,
        user_id=current_user.id,
        title=clean_title[:250],
        subject_name=subject_name.strip()[:190],
        original_filename=filename[:250],
        file_size_bytes=len(data),
        storage_backend=storage_service.backend_name,
        storage_key=storage_key,
        status="indexing",
    )
    db.add(doc)
    await db.commit()

    if sync_index:
        await process_document_pipeline(doc.id)
        await db.refresh(doc)
    else:
        background_tasks.add_task(process_document_pipeline, doc.id)

    return DocumentOut.model_validate(doc)


@router.get("/{doc_id}", response_model=DocumentDetailOut)
async def get_document_detail(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Document)
        .options(selectinload(Document.units).selectinload(DocumentUnit.topics))
        .where(Document.id == doc_id, Document.user_id == current_user.id)
    )
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    prog_res = await db.execute(
        select(TopicProgress).where(
            TopicProgress.user_id == current_user.id, TopicProgress.document_id == doc.id
        )
    )
    prog_map = {p.topic_id: p.status for p in prog_res.scalars().all()}

    units_out: list[UnitOut] = []
    total_topics = 0
    completed_topics = 0
    for u in sorted(doc.units, key=lambda x: x.unit_number):
        topics_out: list[TopicOut] = []
        for t in sorted(u.topics, key=lambda x: x.order_index):
            st = prog_map.get(t.id, "not_started")
            total_topics += 1
            if st == "completed":
                completed_topics += 1
            t_out = TopicOut.model_validate(t)
            t_out.progress_status = st
            topics_out.append(t_out)
        u_out = UnitOut.model_validate(u)
        u_out.topics = topics_out
        units_out.append(u_out)

    detail = DocumentDetailOut.model_validate(doc)
    detail.units = units_out
    detail.total_topics = total_topics
    detail.completed_topics = completed_topics
    return detail


@router.get("/{doc_id}/file")
async def get_private_pdf_file(
    doc_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Owner-verified private PDF streaming endpoint with Range support. Never exposes public URLs."""
    doc = await _get_owned_doc(db, doc_id, current_user.id)
    try:
        total_size = storage_service.get_object_size(doc.storage_key)
    except Exception:
        raise HTTPException(status_code=404, detail="PDF file unavailable in private storage.")

    range_header = request.headers.get("range")
    if range_header:
        m = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else min(total_size - 1, start + 1024 * 1024 - 1)
            end = min(end, total_size - 1)
            if start > end or start >= total_size:
                raise HTTPException(status_code=416, detail="Invalid byte range.")
            chunk = storage_service.read_bytes(doc.storage_key, start, end)
            return Response(
                content=chunk,
                status_code=206,
                media_type="application/pdf",
                headers={
                    "Content-Range": f"bytes {start}-{end}/{total_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(len(chunk)),
                    "Cache-Control": "private, no-store",
                },
            )

    content = storage_service.read_bytes(doc.storage_key)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(len(content)),
            "Content-Disposition": f'inline; filename="{doc.original_filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{doc_id}/reindex")
async def reindex_document(
    doc_id: str,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_owned_doc(db, doc_id, current_user.id)
    doc.status = "indexing"
    doc.error_message = None
    await db.commit()
    background_tasks.add_task(process_document_pipeline, doc.id)
    return {"message": "Re-indexing started.", "document_id": doc.id}


@router.delete("/{doc_id}")
async def delete_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_owned_doc(db, doc_id, current_user.id)
    storage_service.delete_object(doc.storage_key)
    await db.delete(doc)
    await db.commit()
    return {"message": "Document deleted securely."}


# --- Editable Unit & Topic Structure Endpoints ---
@router.post("/{doc_id}/units", response_model=UnitOut, status_code=201)
async def create_unit(
    doc_id: str,
    payload: UnitCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_owned_doc(db, doc_id, current_user.id)
    res = await db.execute(select(DocumentUnit).where(DocumentUnit.document_id == doc.id))
    existing = list(res.scalars().all())
    next_num = max((u.unit_number for u in existing), default=0) + 1
    p_end = max(payload.page_start, min(doc.page_count or payload.page_end, payload.page_end))
    unit = DocumentUnit(
        document_id=doc.id,
        unit_number=next_num,
        title=payload.title.strip(),
        page_start=payload.page_start,
        page_end=p_end,
    )
    db.add(unit)
    await db.commit()
    await db.refresh(unit)
    return UnitOut.model_validate(unit)


@router.patch("/{doc_id}/units/{unit_id}", response_model=UnitOut)
async def update_unit(
    doc_id: str,
    unit_id: str,
    payload: UnitUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_owned_doc(db, doc_id, current_user.id)
    res = await db.execute(
        select(DocumentUnit).where(DocumentUnit.id == unit_id, DocumentUnit.document_id == doc_id)
    )
    unit = res.scalar_one_or_none()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found.")
    if payload.title is not None:
        unit.title = payload.title.strip()
    if payload.page_start is not None:
        unit.page_start = payload.page_start
    if payload.page_end is not None:
        unit.page_end = max(unit.page_start, payload.page_end)
    await db.commit()
    await db.refresh(unit)
    return UnitOut.model_validate(unit)


@router.post("/{doc_id}/topics", response_model=TopicOut, status_code=201)
async def create_topic(
    doc_id: str,
    payload: TopicCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc = await _get_owned_doc(db, doc_id, current_user.id)
    u_res = await db.execute(
        select(DocumentUnit).where(
            DocumentUnit.id == payload.unit_id, DocumentUnit.document_id == doc.id
        )
    )
    if not u_res.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Target unit not found.")

    t_res = await db.execute(select(DocumentTopic).where(DocumentTopic.document_id == doc.id))
    max_order = max((t.order_index for t in t_res.scalars().all()), default=-1) + 1

    topic = DocumentTopic(
        document_id=doc.id,
        unit_id=payload.unit_id,
        order_index=max_order,
        title=payload.title.strip(),
        subtopics=payload.subtopics,
        page_start=payload.page_start,
        page_end=max(payload.page_start, payload.page_end),
        is_user_edited=True,
    )
    db.add(topic)
    await db.commit()
    await db.refresh(topic)
    return TopicOut.model_validate(topic)


@router.patch("/{doc_id}/topics/{topic_id}", response_model=TopicOut)
async def update_topic(
    doc_id: str,
    topic_id: str,
    payload: TopicUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_owned_doc(db, doc_id, current_user.id)
    res = await db.execute(
        select(DocumentTopic).where(
            DocumentTopic.id == topic_id, DocumentTopic.document_id == doc_id
        )
    )
    topic = res.scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")

    for field, val in payload.model_dump(exclude_unset=True).items():
        if val is not None:
            setattr(topic, field, val.strip() if isinstance(val, str) else val)
    topic.page_end = max(topic.page_start, topic.page_end)
    topic.is_user_edited = True
    topic.cached_explanation = None
    await db.commit()
    await db.refresh(topic)
    return TopicOut.model_validate(topic)


@router.delete("/{doc_id}/topics/{topic_id}")
async def delete_topic(
    doc_id: str,
    topic_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_owned_doc(db, doc_id, current_user.id)
    res = await db.execute(
        select(DocumentTopic).where(
            DocumentTopic.id == topic_id, DocumentTopic.document_id == doc_id
        )
    )
    topic = res.scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")
    await db.delete(topic)
    await db.commit()
    return {"message": "Topic removed."}
