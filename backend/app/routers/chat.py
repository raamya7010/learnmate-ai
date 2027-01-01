import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import get_current_user
from app.models import ChatMessage, ChatSession, Document, StudentProfile, User
from app.schemas import ChatRequest
from app.services.ai_service import (
    AIServiceError,
    detect_language_and_intent,
    stream_chat_answer,
)
from app.services.pdf_export_service import build_formatted_pdf, sanitize_filename
from app.services.rag_service import retrieve_relevant_chunks

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.get("/sessions")
async def list_chat_sessions(
    document_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ChatSession).where(ChatSession.user_id == current_user.id)
    if document_id:
        stmt = stmt.where(ChatSession.document_id == document_id)
    res = await db.execute(stmt.order_by(ChatSession.updated_at.desc()).limit(50))
    sessions = list(res.scalars().all())
    return [
        {
            "id": s.id,
            "document_id": s.document_id,
            "title": s.title,
            "preferred_language": s.preferred_language,
            "created_at": s.created_at,
            "updated_at": s.updated_at,
        }
        for s in sessions
    ]


@router.get("/sessions/{session_id}")
async def get_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    return {
        "id": session.id,
        "document_id": session.document_id,
        "title": session.title,
        "preferred_language": session.preferred_language,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "detected_language": m.detected_language,
                "intent": m.intent,
                "citations": m.citations,
                "created_at": m.created_at,
            }
            for m in session.messages
        ],
    }


@router.delete("/sessions/{session_id}")
async def delete_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == current_user.id
        )
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    await db.delete(session)
    await db.commit()
    return {"message": "Chat session deleted."}


@router.get("/sessions/{session_id}/pdf")
async def download_chat_session_pdf(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    subject_name = "AI Chat"
    doc_title = ""
    if session.document_id:
        d_res = await db.execute(select(Document).where(Document.id == session.document_id))
        doc = d_res.scalar_one_or_none()
        if doc:
            doc_title = doc.title
            subject_name = doc.subject_name or doc.title

    md_parts = []
    for m in session.messages:
        if m.role == "user":
            md_parts.append(f"### Student Question\n{m.content}\n")
        else:
            cites = (
                f"\n*Cited Pages: {', '.join(str(p) for p in m.citations)}*"
                if m.citations
                else ""
            )
            md_parts.append(f"### LearnMate AI Response\n{m.content}{cites}\n\n---\n")

    pdf_bytes = build_formatted_pdf(
        title=session.title or "AI Study Conversation",
        feature_type="ai_chat",
        subject_name=subject_name,
        topic_name=doc_title or session.title,
        answer_markdown="\n".join(md_parts) or "Empty conversation.",
        generated_at=session.updated_at or session.created_at,
        metadata={"language": session.preferred_language},
    )
    fname = sanitize_filename(f"{subject_name}_{session.title}")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/stream")
async def chat_stream(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Resolve or create chat session
    session: ChatSession | None = None
    if payload.session_id:
        s_res = await db.execute(
            select(ChatSession)
            .options(selectinload(ChatSession.messages))
            .where(ChatSession.id == payload.session_id, ChatSession.user_id == current_user.id)
        )
        session = s_res.scalar_one_or_none()
        if not session:
            raise HTTPException(status_code=404, detail="Chat session not found.")
    else:
        session = ChatSession(
            user_id=current_user.id,
            document_id=payload.document_id,
            title=payload.message[:60].strip() or "New Study Chat",
            preferred_language=payload.language,
        )
        db.add(session)
        await db.flush()

    doc_title: str | None = None
    pdf_context = ""
    cited_pages: list[int] = []
    target_doc_id = payload.document_id or session.document_id

    if target_doc_id:
        d_res = await db.execute(
            select(Document).where(
                Document.id == target_doc_id, Document.user_id == current_user.id
            )
        )
        doc = d_res.scalar_one_or_none()
        if doc:
            doc_title = doc.title
            if doc.status == "ready":
                chunks = await retrieve_relevant_chunks(db, doc.id, payload.message, top_k=7)
                if chunks:
                    pdf_context = "\n\n".join(c.content for c in chunks)
                    cited_pages = sorted({c.page_number for c in chunks})

    # Load academic profile summary
    p_res = await db.execute(
        select(StudentProfile).where(StudentProfile.user_id == current_user.id)
    )
    prof = p_res.scalar_one_or_none()
    profile_summary = (
        f"{prof.name}, {prof.course} ({prof.department}), {prof.university}, Regulation {prof.regulation}, Sem {prof.semester}"
        if prof
        else current_user.full_name
    )

    # Classify language & intent
    intent_meta = await detect_language_and_intent(payload.message)
    detected_lang = (
        payload.language
        if payload.language.lower() != "auto"
        else intent_meta.get("language", "English")
    )

    # Save user message
    user_msg = ChatMessage(
        session_id=session.id,
        role="user",
        content=payload.message,
        detected_language=detected_lang,
        intent=intent_meta.get("intent", "general"),
    )
    db.add(user_msg)
    await db.commit()

    # Build history list before streaming
    hist_res = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at)
    )
    history_msgs = [
        {"role": m.role, "content": m.content}
        for m in list(hist_res.scalars().all())[:-1]
    ]

    session_id = session.id

    async def event_generator():
        yield f"data: {json.dumps({'type': 'meta', 'session_id': session_id, 'detected_language': detected_lang, 'intent': intent_meta.get('intent', 'general'), 'citations': cited_pages})}\n\n"
        full_reply = []
        try:
            async for chunk in stream_chat_answer(
                message=payload.message,
                history=history_msgs,
                pdf_context=pdf_context,
                doc_title=doc_title,
                profile_summary=profile_summary,
                language=payload.language,
                intent_meta=intent_meta,
            ):
                full_reply.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'text': chunk})}\n\n"

            complete_text = "".join(full_reply)
            # Persist assistant message using fresh session
            from app.database import AsyncSessionLocal

            async with AsyncSessionLocal() as save_db:
                save_db.add(
                    ChatMessage(
                        session_id=session_id,
                        role="assistant",
                        content=complete_text,
                        detected_language=detected_lang,
                        intent=intent_meta.get("intent", "general"),
                        citations=cited_pages,
                    )
                )
                await save_db.execute(
                    update(ChatSession)
                    .where(ChatSession.id == session_id)
                    .values(updated_at=datetime.now(timezone.utc))
                )
                await save_db.commit()

            yield f"data: {json.dumps({'type': 'done', 'session_id': session_id, 'citations': cited_pages})}\n\n"
        except AIServiceError as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': f'Chat failed: {exc}'})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
