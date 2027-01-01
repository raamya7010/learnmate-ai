import asyncio
import html
import json
import re
from typing import Any, AsyncGenerator
from google import genai
from google.genai import types

from app.config import get_settings

settings = get_settings()


def _unescape_obj(obj: Any) -> Any:
    """Recursively decode HTML entities (e.g. &#x36;0m -> 60m) in parsed JSON outputs."""
    if isinstance(obj, str):
        return html.unescape(obj)
    if isinstance(obj, list):
        return [_unescape_obj(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _unescape_obj(v) for k, v in obj.items()}
    return obj


class AIServiceError(Exception):
    pass


def _get_client() -> genai.Client:
    if not settings.GEMINI_API_KEY:
        raise AIServiceError(
            "GEMINI_API_KEY is not configured on the server. Add your Google Gemini API key in backend environment variables."
        )
    return genai.Client(
        api_key=settings.GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=35_000),
    )


def _model_chain(use_lite: bool = False) -> list[str]:
    raw = (
        [
            settings.GEMINI_LITE_MODEL,
            "gemini-3-flash-preview",
            settings.GEMINI_FALLBACK_MODEL,
            settings.GEMINI_PRIMARY_MODEL,
        ]
        if use_lite
        else [
            settings.GEMINI_PRIMARY_MODEL,
            settings.GEMINI_FALLBACK_MODEL,
            "gemini-3-flash-preview",
            settings.GEMINI_LITE_MODEL,
        ]
    )
    return list(dict.fromkeys(m for m in raw if m))


def _language_instruction(language: str, user_text: str = "") -> str:
    if language and language.lower() != "auto":
        return (
            f"Respond strictly in **{language}** (keeping essential technical terms clearly explained). "
            "If Tanglish is requested, write natural Tamil-English code-mixed explanations in Latin script."
        )
    return (
        "Automatically detect the language of the student's message "
        "(e.g., English, Tamil, Tanglish / code-mixed Tamil in English letters, Hindi, Malayalam, Telugu, etc.) "
        "and respond in that exact same language and style."
    )


async def generate_content_with_fallback(
    contents: list | str,
    system_instruction: str,
    temperature: float = 0.3,
    response_mime_type: str | None = None,
    use_lite: bool = False,
) -> str:
    client = _get_client()
    models_to_try = _model_chain(use_lite=use_lite)

    last_err: Exception | None = None
    for model_name in models_to_try:
        use_thinking_cfg = "lite" not in model_name.lower()
        for attempt in range(2):
            try:
                cfg_kwargs: dict = {
                    "system_instruction": system_instruction,
                    "temperature": temperature,
                }
                if response_mime_type:
                    cfg_kwargs["response_mime_type"] = response_mime_type
                if use_thinking_cfg:
                    cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                        thinking_level="low"
                    )

                def _call():
                    return client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )

                resp = await asyncio.to_thread(_call)
                if resp and resp.text:
                    return resp.text
            except Exception as exc:
                last_err = exc
                err_str = str(exc)
                if use_thinking_cfg and (
                    "thinking" in err_str.lower() or "INVALID_ARGUMENT" in err_str
                ):
                    use_thinking_cfg = False
                    continue
                if any(
                    code in err_str
                    for code in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE")
                ):
                    await asyncio.sleep(1.2 * (attempt + 1))
                    continue
                break
    raise AIServiceError(f"Gemini generation failed: {last_err}")


async def stream_content_with_fallback(
    contents: list | str,
    system_instruction: str,
    temperature: float = 0.35,
) -> AsyncGenerator[str, None]:
    """Stream text chunks from Gemini asynchronously."""
    client = _get_client()
    models_to_try = _model_chain(use_lite=False)
    last_err: Exception | None = None

    for model_name in models_to_try:
        for use_thinking_cfg in (
            [True, False] if "lite" not in model_name.lower() else [False]
        ):
            try:
                queue: asyncio.Queue[str | None] = asyncio.Queue()
                loop = asyncio.get_running_loop()

                def _worker():
                    try:
                        cfg_kwargs: dict = {
                            "system_instruction": system_instruction,
                            "temperature": temperature,
                        }
                        if use_thinking_cfg:
                            cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                                thinking_level="low"
                            )
                        for chunk in client.models.generate_content_stream(
                            model=model_name,
                            contents=contents,
                            config=types.GenerateContentConfig(**cfg_kwargs),
                        ):
                            if chunk.text:
                                loop.call_soon_threadsafe(queue.put_nowait, chunk.text)
                    except Exception as inner_exc:
                        loop.call_soon_threadsafe(queue.put_nowait, f"__ERR__:{inner_exc}")
                    finally:
                        loop.call_soon_threadsafe(queue.put_nowait, None)

                task = asyncio.create_task(asyncio.to_thread(_worker))
                emitted_any = False
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    if item.startswith("__ERR__:"):
                        raise RuntimeError(item[len("__ERR__:") :])
                    emitted_any = True
                    yield item
                await task
                if emitted_any:
                    return
            except Exception as exc:
                last_err = exc
                err_str = str(exc)
                if use_thinking_cfg and (
                    "thinking" in err_str.lower() or "INVALID_ARGUMENT" in err_str
                ):
                    continue
                break
    raise AIServiceError(f"Gemini streaming failed: {last_err}")


def _build_multimodal_contents(prompt_text: str, page_images: list[tuple[int, bytes]] | None = None) -> list:
    parts: list = [prompt_text]
    if page_images:
        for pg, img_bytes in page_images:
            parts.append(f"[Attached visual snapshot of PDF Page {pg} for diagram/table/scan inspection:]")
            parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
    return parts


async def generate_full_pdf_explanation(
    doc_title: str,
    subject_name: str,
    units_summary: str,
    representative_excerpts: str,
    language: str = "auto",
) -> str:
    sys_prompt = (
        "You are LearnMate AI, an expert college tutor. "
        "Provide a comprehensive, clear, structured full-document explanation organized by Units, Chapters, and Topics. "
        "Use ONLY the provided PDF structure and excerpts as the primary source, citing page numbers like [Page 4]. "
        "Clearly separate 'From Your PDF' facts from a brief 'Additional Study Intuition' section. "
        + _language_instruction(language)
    )
    prompt = f"""Document Title: {doc_title}
Subject: {subject_name or 'General Subject'}

Complete Document Unit & Topic Outline:
{units_summary}

Representative Page Excerpts Across Units:
{representative_excerpts}

Produce a complete, student-friendly structured explanation covering all Units and key topics in order, with page references."""
    return await generate_content_with_fallback(prompt, sys_prompt, temperature=0.25)


async def generate_topic_explanation(
    doc_title: str,
    unit_title: str,
    topic_title: str,
    subtopics: list[str],
    page_start: int,
    page_end: int,
    pdf_context: str,
    page_images: list[tuple[int, bytes]] | None = None,
    include_examples: bool = True,
    language: str = "auto",
) -> str:
    sys_prompt = (
        "You are LearnMate AI, a thorough college professor and exam mentor. "
        "Explain the requested topic completely using the provided PDF pages (and attached page snapshots for diagrams/tables if present). "
        "Structure your response into TWO clearly separated sections:\n"
        "1. `## 📄 From Your PDF (Pages {ps}–{pe})` — Cover definition, characteristics, advantages, disadvantages, technical terms, step-by-step processes, tables, and diagram explanations strictly grounded in the PDF with [Page X] citations. Never invent PDF claims.\n"
        "2. `## 💡 Simple Explanation & Real-World Examples` — Provide an easy intuitive breakdown and relevant real-world practical example (clearly marked as supplementary beyond the PDF).\n"
        .format(ps=page_start, pe=page_end)
        + _language_instruction(language)
    )
    sub_str = ", ".join(subtopics) if subtopics else "All concepts within this page range"
    prompt = f"""Document: {doc_title}
Unit: {unit_title}
Topic: {topic_title} (Pages {page_start}–{page_end})
Subtopics to cover: {sub_str}
Include real-world examples: {include_examples}

PDF Content (Pages {page_start}–{page_end}):
{pdf_context}

Explain every relevant point thoroughly without skipping technical terms, tables, or diagrams."""
    contents = _build_multimodal_contents(prompt, page_images)
    return await generate_content_with_fallback(contents, sys_prompt, temperature=0.25)


async def generate_topic_search_answer(
    doc_title: str,
    query: str,
    retrieved_context: str,
    page_images: list[tuple[int, bytes]] | None = None,
    language: str = "auto",
) -> str:
    sys_prompt = (
        "You are LearnMate AI. The student asked for a specific topic from their uploaded PDF. "
        "Synthesize relevant information across all retrieved sections, include related subtopics, avoid unrelated fluff, and cite exact PDF page numbers [Page X]. "
        "If the PDF does not cover something, explicitly say so. "
        "Separate `## 📄 From Your PDF` from `## 💡 Additional Explanation & Examples`. "
        + _language_instruction(language, query)
    )
    prompt = f"""Document: {doc_title}
Requested Topic / Query: {query}

Retrieved PDF Passages:
{retrieved_context}

Provide a structured, accurate explanation with page citations."""
    return await generate_content_with_fallback(
        _build_multimodal_contents(prompt, page_images), sys_prompt, temperature=0.25
    )


async def generate_real_world_examples(
    topic: str,
    domain: str,
    pdf_context: str,
    language: str = "auto",
) -> str:
    sys_prompt = (
        "You are LearnMate AI. Generate practical, industry-relevant real-world examples for a college concept. "
        "Good domains include College Management Systems, Banking Systems, Hospital Management Systems, Online Shopping Applications, and Railway Reservation Systems. "
        "Explicitly label all examples as `## 🌍 Additional Real-World Examples (Beyond Original PDF)` and briefly connect them back to the PDF definition with [Page X] citations if PDF context is provided. "
        + _language_instruction(language, topic)
    )
    domain_hint = (
        f"Focus especially on the **{domain}** domain plus one additional relatable system."
        if domain and domain != "auto"
        else "Choose the 2 most fitting real-world systems (e.g., Banking, Hospital, College Management, E-Commerce, or Railway Reservation)."
    )
    prompt = f"""Concept / Topic: {topic}
{domain_hint}

PDF Context (if available):
{pdf_context or 'No PDF excerpt attached; focus on accurate concept-to-industry mapping.'}

Include:
1. Quick recap from PDF (if context provided)
2. Real-world system scenarios showing exactly how the concept works step-by-step
3. Practical comparison or industry why-it-matters summary."""
    return await generate_content_with_fallback(prompt, sys_prompt, temperature=0.4)


async def detect_language_and_intent(message: str) -> dict:
    """Zero-latency deterministic language & intent routing so SSE streaming begins immediately."""
    marks_match = re.search(r"\b(\d{1,2})\s*(?:marks?|mark|m)\b", message, re.IGNORECASE)
    marks_val = int(marks_match.group(1)) if marks_match else None
    msg_lower = message.lower()

    # Script / Tanglish / Indian language detection
    if re.search(r"[\u0B80-\u0BFF]", message):
        lang = "Tamil"
    elif re.search(r"[\u0900-\u097F]", message):
        lang = "Hindi"
    elif re.search(r"[\u0D00-\u0D7F]", message):
        lang = "Malayalam"
    elif re.search(r"[\u0C00-\u0C7F]", message):
        lang = "Telugu"
    elif re.search(
        r"\b(tanglish|pannunga|sollunga|epdi|enna|puriyala|la\s|ah\s|ku\s|oda|illai|iruku|podunga)\b",
        msg_lower,
    ):
        lang = "Tanglish"
    else:
        lang = "English"

    if marks_val:
        intent = "exam_answer"
    elif any(k in msg_lower for k in ("compare", "difference", "vs", "versus", "distinguish")):
        intent = "comparison"
    elif any(k in msg_lower for k in ("example", "real world", "real-world", "scenario")):
        intent = "example_request"
    elif any(k in msg_lower for k in ("step by step", "step-by-step", "steps")):
        intent = "step_by_step"
    elif any(k in msg_lower for k in ("summarize", "summary", "short notes", "overview")):
        intent = "summary"
    elif any(k in msg_lower for k in ("simple", "simply", "easy", "eli5")):
        intent = "simple_explanation"
    elif any(k in msg_lower for k in ("detail", "detailed", "in-depth", "thorough")):
        intent = "detailed_explanation"
    else:
        intent = "general"

    return {"language": lang, "intent": intent, "marks": marks_val}


async def stream_chat_answer(
    message: str,
    history: list[dict],
    pdf_context: str,
    doc_title: str | None,
    profile_summary: str,
    language: str = "auto",
    intent_meta: dict | None = None,
) -> AsyncGenerator[str, None]:
    lang_inst = _language_instruction(language, message)
    marks_note = ""
    if intent_meta and intent_meta.get("marks"):
        m = intent_meta["marks"]
        marks_note = (
            f"\nThe student requested a **{m}-mark** answer—dynamically structure the depth, headings, point count, and examples/diagrams to match a {m}-mark university exam answer."
        )

    sys_prompt = f"""You are LearnMate AI, a warm, brilliant college learning assistant.
{lang_inst}
{marks_note}

Student Academic Context: {profile_summary or 'College Student'}
Active PDF: {doc_title or 'No PDF selected (General Subject Help)'}

Grounding Rules:
- When PDF excerpts are provided below and relevant to the question, use the PDF as your PRIMARY source and cite exact page numbers like [Page X].
- Never claim something is in the PDF if it is not in the excerpts.
- Clearly distinguish `From Your PDF` facts from `Additional Explanation / Examples` whenever supplementing with extra clarity or real-world examples.
- Adapt naturally to the student's intent (simple explanation, step-by-step, comparison table, example, summary, or marks-oriented answer)."""

    history_text = "\n".join(
        f"{'Student' if h['role'] == 'user' else 'LearnMate AI'}: {h['content'][:1200]}"
        for h in history[-6:]
    )
    prompt = f"""Recent Conversation:
{history_text or 'None'}

Retrieved PDF Context:
{pdf_context or 'No PDF attached for this query.'}

Current Student Question:
{message}"""

    async for chunk in stream_content_with_fallback(prompt, sys_prompt, temperature=0.35):
        yield chunk


async def generate_dynamic_marks_answer(
    question: str,
    marks: int,
    style: str,
    pdf_context: str,
    doc_title: str | None,
    profile_summary: str,
    language: str = "auto",
) -> str:
    if marks <= 2:
        depth_guide = (
            f"Write strictly a concise {marks}-mark university short answer (~50-100 words): "
            "1 crisp definition + 2-3 key points or a short formula/example. No long essays."
        )
    elif marks <= 5:
        depth_guide = (
            f"Write strictly a {marks}-mark structured short-essay answer (~160-240 words): "
            "definition, 4-5 clear bullet points with brief explanations, and 1 relevant example."
        )
    elif marks <= 8:
        depth_guide = (
            f"Write strictly a {marks}-mark medium-detailed university answer (~280-420 words): "
            "definition, structured subheadings, 5-6 detailed points, ASCII/text diagram or comparison table where useful, and 1 practical example."
        )
    elif marks <= 13:
        depth_guide = (
            f"Write strictly a comprehensive {marks}-mark university exam answer (~500-750 words): "
            "formal introduction/definition, architecture or step-by-step working, labeled subheadings, ASCII diagram or structured table, advantages/limitations, and a practical example."
        )
    else:
        depth_guide = (
            f"Write strictly a full-length {marks}-mark university essay answer (~800-1200+ words): "
            "formal introduction, complete theoretical depth, well-labeled subheadings, ASCII diagram, comparison/property table, step-by-step mechanism, advantages & limitations, real-world application, and crisp conclusion."
        )

    sys_prompt = (
        f"You are LearnMate AI, an expert university exam coach.\n"
        f"Student Academic Profile: {profile_summary or 'College Student'}\n"
        f"Exact Target Marks: **{marks} Marks** | Style: **{style}**\n"
        f"Depth Calibration: {depth_guide}\n"
        "STRICT RULES:\n"
        f"- Generate ONE cohesive answer tailored specifically to **{marks} marks**.\n"
        "- Do NOT split your output into unrelated mark buckets (never output separate 2-mark, 6-mark, or 16-mark sections).\n"
        "- Use the uploaded PDF excerpts as your PRIMARY source with [Page X] citations when available.\n"
        "- Clearly separate `From Your PDF` facts from `Additional Explanation & Examples` if adding outside clarity, without repeating points unnecessarily.\n"
        + _language_instruction(language, question)
    )
    prompt = f"""Subject PDF: {doc_title or 'General Subject'}
Exam Question: {question}
Exact Requested Marks: {marks}

PDF Reference Excerpts:
{pdf_context or 'No PDF context provided; generate a standard university-grade answer clearly marked as general academic reference.'}

Write the complete {marks}-mark exam-oriented answer now."""
    return await generate_content_with_fallback(prompt, sys_prompt, temperature=0.25)


async def generate_important_questions_and_revision(
    doc_title: str,
    unit_title: str | None,
    pdf_context: str,
    mode: str,  # "important_questions" | "quick_revision"
    language: str = "auto",
    units_outline: str = "",
) -> str:
    if mode == "quick_revision":
        sys_prompt = (
            "You are LearnMate AI. Create a thorough, high-yield **Quick Revision Cheat Sheet** covering ALL units and pages present in the provided PDF content. "
            "For every unit/topic in the PDF, include: (1) Clear definitions & explanations, (2) Key technical terms & formulas, (3) Concrete examples, and (4) Structured comparison tables wherever two or more concepts exist. "
            "Cite exact PDF page numbers like [Page X] throughout, and never restrict coverage to only Page 1. "
            "Clearly distinguish `From Your PDF` facts from any brief `Additional Exam Tip`. "
            + _language_instruction(language)
        )
        task = "Generate a complete, multi-unit Quick Revision Cheat Sheet covering all pages and topics."
    else:
        sys_prompt = (
            "You are LearnMate AI. Generate high-probability **Important Exam Questions** covering EVERY unit and page range provided in the PDF content. "
            "Organize unit-by-unit (with 2-Mark Short Questions, 6-Mark/8-Mark Medium Questions, and 13-Mark/16-Mark Long Questions per unit) with brief answer hints and exact [Page X] citations. "
            "Label these clearly as AI-generated study practice questions grounded in the uploaded PDF—NEVER claim they are previous-year university papers. "
            + _language_instruction(language)
        )
        task = "Generate important exam questions spanning all units and pages of the PDF with [Page X] references."

    outline_block = f"\nDocument Structure Outline:\n{units_outline}\n" if units_outline else ""
    prompt = f"""Document: {doc_title}
Scope: {unit_title or 'Complete PDF (All Units & All Pages)'}
Task: {task}
{outline_block}
PDF Content Across All Pages:
{pdf_context}"""
    return await generate_content_with_fallback(prompt, sys_prompt, temperature=0.3)


async def generate_quiz_questions(
    doc_title: str,
    scope_title: str,
    pdf_context: str,
    num_questions: int = 5,
    language: str = "auto",
) -> list[dict]:
    sys_prompt = (
        "You are LearnMate AI. Generate accurate, exam-relevant multiple-choice questions strictly grounded in the provided PDF content. "
        + _language_instruction(language)
    )
    prompt = f"""Document: {doc_title}
Scope: {scope_title}
Number of MCQs: {num_questions}

PDF Content:
{pdf_context}

Return strict JSON array under key "questions":
{{
  "questions": [
    {{
      "question": "...",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_index": 0,
      "explanation": "Why this is correct (with [Page X] citation)",
      "topic_tag": "Specific topic name",
      "page_ref": 1
    }}
  ]
}}"""
    raw = await generate_content_with_fallback(
        prompt, sys_prompt, temperature=0.25, response_mime_type="application/json"
    )
    data = _unescape_obj(json.loads(raw))
    return data.get("questions", [])


async def evaluate_student_answer(
    question: str,
    marks_allocated: int,
    student_answer: str,
    pdf_context: str,
    language: str = "auto",
) -> dict:
    sys_prompt = (
        "You are LearnMate AI, a fair and constructive university examiner. "
        "Evaluate the student's written answer against the PDF reference content and marks weightage. "
        + _language_instruction(language, student_answer)
    )
    prompt = f"""Question ({marks_allocated} Marks): {question}

PDF Reference Material:
{pdf_context or 'No PDF context provided; evaluate against standard academic correctness.'}

Student's Submitted Answer:
{student_answer}

Return strict JSON:
{{
  "score_awarded": 7.5,
  "max_marks": {marks_allocated},
  "verdict": "Good foundation, missing key diagram/advantages",
  "strengths": ["..."],
  "missing_concepts": ["..."],
  "missed_keywords": ["..."],
  "mistakes": ["..."],
  "improvement_tips": ["..."],
  "improved_model_answer": "Well-structured model answer for {marks_allocated} marks..."
}}"""
    raw = await generate_content_with_fallback(
        prompt, sys_prompt, temperature=0.2, response_mime_type="application/json"
    )
    return _unescape_obj(json.loads(raw))


async def generate_revision_plan(
    doc_title: str,
    exam_date: str,
    days_remaining: int,
    hours_per_day: int,
    topics_status: list[dict],
    weak_topics: list[str],
    language: str = "auto",
) -> dict:
    sys_prompt = (
        "You are LearnMate AI, a strategic exam coach. Build a realistic, prioritized day-by-day last-minute revision schedule. "
        "Prioritize weak topics and uncompleted topics first, then rapid mock-test/PYQ revision before the exam day. "
        "Output plain UTF-8 text only—never encode numbers or punctuation as HTML entities. "
        + _language_instruction(language)
    )
    prompt = f"""Subject PDF: {doc_title}
Exam Date: {exam_date}
Days Remaining: {days_remaining}
Study Hours/Day: {hours_per_day}
Detected Weak Topics: {json.dumps(weak_topics)}
Topics & Status: {json.dumps(topics_status[:80])}

Return strict JSON:
{{
  "strategy_summary": "...",
  "priority_weak_topics": ["..."],
  "days": [
    {{
      "day_number": 1,
      "date_label": "Day 1",
      "focus": "...",
      "tasks": [
        {{"id": "d1-t1", "title": "...", "duration_mins": 60, "priority": "high", "pages": "1-8"}}
      ]
    }}
  ]
}}"""
    raw = await generate_content_with_fallback(
        prompt, sys_prompt, temperature=0.25, response_mime_type="application/json"
    )
    return _unescape_obj(json.loads(raw))
