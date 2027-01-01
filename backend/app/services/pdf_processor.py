import asyncio
import json
import os
import re
from dataclasses import dataclass
import fitz  # PyMuPDF
import pdfplumber
from google import genai
from google.genai import types
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.models import Document, DocumentChunk, DocumentTopic, DocumentUnit
from app.services.rag_service import embed_texts
from app.services.storage_service import storage_service

settings = get_settings()


@dataclass
class ExtractedPage:
    page_number: int
    text: str
    tables_markdown: list[str]
    has_diagram: bool
    is_scanned: bool
    headings: list[str]


def _table_to_markdown(table: list[list[str | None]]) -> str:
    cleaned = [
        [re.sub(r"\s+", " ", (cell or "")).strip() for cell in row]
        for row in table
        if row and any((c or "").strip() for c in row)
    ]
    if len(cleaned) < 2:
        return ""
    col_count = max(len(r) for r in cleaned)
    normalized = [r + [""] * (col_count - len(r)) for r in cleaned]
    header = "| " + " | ".join(normalized[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    rows = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, sep, *rows])


def _extract_pages_streaming(pdf_path: str) -> tuple[int, list[dict], list[ExtractedPage]]:
    """Stream through PDF 1 page at a time to keep memory footprint low."""
    doc = fitz.open(pdf_path)
    page_count = len(doc)
    raw_toc = doc.get_toc(simple=True)  # [[level, title, page], ...]
    toc_entries = [
        {"level": lvl, "title": title.strip(), "page": max(1, min(page_count, pg))}
        for lvl, title, pg in raw_toc
        if title and title.strip()
    ]

    extracted: list[ExtractedPage] = []

    with pdfplumber.open(pdf_path) as plumber_doc:
        for idx in range(page_count):
            page_num = idx + 1
            fitz_page = doc[idx]
            text = fitz_page.get_text("text") or ""

            # Detect headings by font size heuristics
            headings: list[str] = []
            try:
                blocks = fitz_page.get_text("dict").get("blocks", [])
                font_sizes = []
                lines_meta: list[tuple[float, str]] = []
                for blk in blocks:
                    for line in blk.get("lines", []):
                        spans = line.get("spans", [])
                        if not spans:
                            continue
                        line_text = "".join(s.get("text", "") for s in spans).strip()
                        if not line_text:
                            continue
                        max_sz = max(float(s.get("size", 10.0)) for s in spans)
                        font_sizes.append(max_sz)
                        lines_meta.append((max_sz, line_text))

                if font_sizes:
                    sorted_sz = sorted(font_sizes)
                    median_sz = sorted_sz[len(sorted_sz) // 2]
                    for sz, ltext in lines_meta:
                        is_unit_or_num = bool(
                            re.match(
                                r"^(unit|chapter|module|section|\d+(\.\d+)*)\b",
                                ltext.strip(),
                                re.IGNORECASE,
                            )
                        )
                        if (sz >= median_sz * 1.18 or is_unit_or_num) and 3 <= len(ltext) <= 140:
                            headings.append(ltext)
            except Exception:
                pass

            # Detect diagrams / images
            img_count = len(fitz_page.get_images(full=False))
            draw_count = len(fitz_page.get_drawings())
            has_diagram = img_count > 0 or draw_count > 15
            is_scanned = len(text.strip()) < 45

            # Extract tables safely via pdfplumber
            tables_md: list[str] = []
            try:
                p_page = plumber_doc.pages[idx]
                tables = p_page.extract_tables() or []
                for tbl in tables[:5]:
                    md = _table_to_markdown(tbl)
                    if md:
                        tables_md.append(md)
            except Exception:
                pass

            extracted.append(
                ExtractedPage(
                    page_number=page_num,
                    text=text.strip(),
                    tables_markdown=tables_md,
                    has_diagram=has_diagram,
                    is_scanned=is_scanned,
                    headings=headings[:8],
                )
            )

    doc.close()
    return page_count, toc_entries, extracted


def _chunk_page(page: ExtractedPage, chunk_size: int = 1800, overlap: int = 200) -> list[str]:
    parts: list[str] = []
    combined = page.text
    if page.tables_markdown:
        combined += "\n\n[Extracted Tables on Page " + str(page.page_number) + "]\n" + "\n\n".join(
            page.tables_markdown
        )
    if not combined.strip():
        combined = f"[Page {page.page_number} contains scanned/visual content with minimal selectable text]"

    if len(combined) <= chunk_size:
        return [f"[Page {page.page_number}]\n{combined}"]

    start = 0
    while start < len(combined):
        end = min(len(combined), start + chunk_size)
        snippet = combined[start:end].strip()
        if snippet:
            parts.append(f"[Page {page.page_number}]\n{snippet}")
        if end >= len(combined):
            break
        start = max(start + 1, end - overlap)
    return parts


def _heuristic_structure(
    page_count: int, toc_entries: list[dict], pages: list[ExtractedPage]
) -> list[dict]:
    """Build contiguous Unit -> Topic structure covering pages 1..page_count with zero gaps."""
    if toc_entries:
        # Group level-1 TOC entries as units, deeper entries as topics
        units: list[dict] = []
        min_lvl = min(e["level"] for e in toc_entries)
        top_entries = [e for e in toc_entries if e["level"] == min_lvl]

        for idx, entry in enumerate(top_entries):
            p_start = entry["page"]
            p_end = (
                max(p_start, top_entries[idx + 1]["page"] - 1)
                if idx + 1 < len(top_entries)
                else page_count
            )
            if idx == 0 and p_start > 1:
                p_start = 1

            sub_entries = [
                e
                for e in toc_entries
                if e["level"] > min_lvl and p_start <= e["page"] <= p_end
            ]
            topics = []
            if sub_entries:
                for t_idx, se in enumerate(sub_entries):
                    t_start = se["page"]
                    t_end = (
                        max(t_start, sub_entries[t_idx + 1]["page"] - 1)
                        if t_idx + 1 < len(sub_entries)
                        else p_end
                    )
                    topics.append(
                        {
                            "title": se["title"][:300],
                            "subtopics": [],
                            "page_start": t_start,
                            "page_end": t_end,
                        }
                    )
            else:
                topics.append(
                    {
                        "title": entry["title"][:300],
                        "subtopics": [],
                        "page_start": p_start,
                        "page_end": p_end,
                    }
                )

            units.append(
                {
                    "unit_number": idx + 1,
                    "title": entry["title"][:280],
                    "page_start": p_start,
                    "page_end": p_end,
                    "topics": topics,
                }
            )
        if units:
            return units

    # Fallback: detect UNIT/CHAPTER lines or group contiguous page windows
    unit_markers: list[tuple[int, str]] = []
    for p in pages:
        for h in p.headings:
            if re.match(r"^(unit|chapter|module)\s+([ivxlcdm]+|\d+)", h, re.IGNORECASE):
                unit_markers.append((p.page_number, h))
                break

    if unit_markers:
        units = []
        for idx, (pg, title) in enumerate(unit_markers):
            p_start = 1 if idx == 0 else pg
            p_end = (
                max(p_start, unit_markers[idx + 1][0] - 1)
                if idx + 1 < len(unit_markers)
                else page_count
            )
            page_topics = []
            for p in pages[p_start - 1 : p_end]:
                for h in p.headings:
                    if h != title and len(h) > 4:
                        page_topics.append((p.page_number, h))
            topics = []
            if page_topics:
                for t_idx, (t_pg, t_title) in enumerate(page_topics[:20]):
                    t_end = (
                        max(t_pg, page_topics[t_idx + 1][0] - 1)
                        if t_idx + 1 < len(page_topics[:20])
                        else p_end
                    )
                    topics.append(
                        {
                            "title": t_title[:300],
                            "subtopics": [],
                            "page_start": t_pg,
                            "page_end": t_end,
                        }
                    )
            else:
                topics.append(
                    {
                        "title": title[:300],
                        "subtopics": [],
                        "page_start": p_start,
                        "page_end": p_end,
                    }
                )
            units.append(
                {
                    "unit_number": idx + 1,
                    "title": title[:280],
                    "page_start": p_start,
                    "page_end": p_end,
                    "topics": topics,
                }
            )
        return units

    # Clean contiguous segmentation when PDF has no TOC or explicit Unit headers
    pages_per_unit = max(5, min(20, (page_count + 4) // 5)) if page_count > 10 else page_count
    units = []
    unit_num = 1
    for start in range(1, page_count + 1, pages_per_unit):
        end = min(page_count, start + pages_per_unit - 1)
        cand_headings = []
        for p in pages[start - 1 : end]:
            for h in p.headings:
                if h not in cand_headings:
                    cand_headings.append(h)
        topics = []
        if cand_headings:
            span = max(1, (end - start + 1) // min(len(cand_headings), 6))
            for idx, h in enumerate(cand_headings[:6]):
                t_start = min(end, start + idx * span)
                t_end = end if idx == min(len(cand_headings), 6) - 1 else min(end, t_start + span - 1)
                topics.append(
                    {"title": h[:300], "subtopics": [], "page_start": t_start, "page_end": t_end}
                )
        else:
            topics.append(
                {
                    "title": f"Section Pages {start}–{end}",
                    "subtopics": [],
                    "page_start": start,
                    "page_end": end,
                }
            )
        units.append(
            {
                "unit_number": unit_num,
                "title": f"Unit {unit_num} (Pages {start}–{end})",
                "page_start": start,
                "page_end": end,
                "topics": topics,
            }
        )
        unit_num += 1
    return units


async def _ai_refine_structure(
    title: str, page_count: int, toc_entries: list[dict], pages: list[ExtractedPage]
) -> list[dict] | None:
    """Use Gemini to organize headings/TOC into a clean Unit -> Topic -> Subtopic map covering 1..N."""
    if not settings.GEMINI_API_KEY:
        return None

    outline_lines = []
    if toc_entries:
        outline_lines.append("PDF TOC:")
        for e in toc_entries[:120]:
            outline_lines.append(f"  L{e['level']} p.{e['page']}: {e['title']}")

    outline_lines.append("\nPage Headings & Snippets:")
    for p in pages[:180]:
        h_str = " | ".join(p.headings[:4]) if p.headings else ""
        snippet = re.sub(r"\s+", " ", p.text[:220]).strip()
        outline_lines.append(f"Page {p.page_number}: [{h_str}] {snippet}")

    prompt = f"""Analyze the structure of the textbook/notes titled "{title}" ({page_count} total pages).
Organize the ENTIRE document from Page 1 to Page {page_count} into sequential Units -> Topics -> Subtopics.
Rules:
1. Cover every page from 1 to {page_count} contiguously without skipping chapters or topics.
2. Every unit must have unit_number (1, 2, ...), title, page_start, page_end, and topics list.
3. Every topic must have title, subtopics (list of short strings), page_start, page_end.
4. Keep page numbers accurate to the source material below.

Source Outline:
{chr(10).join(outline_lines)[:45000]}

Return strict JSON matching:
{{"units": [{{"unit_number": 1, "title": "...", "page_start": 1, "page_end": 10, "topics": [{{"title": "...", "subtopics": ["..."], "page_start": 1, "page_end": 4}}]}}]}}"""

    try:
        client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=45_000),
        )
        models_to_try = list(
            dict.fromkeys(
                [
                    settings.GEMINI_PRIMARY_MODEL,
                    settings.GEMINI_FALLBACK_MODEL,
                    "gemini-3-flash-preview",
                    settings.GEMINI_LITE_MODEL,
                ]
            )
        )
        resp = None
        for m_name in models_to_try:
            try:
                cfg_kwargs: dict = {
                    "response_mime_type": "application/json",
                    "temperature": 0.1,
                }
                if "lite" not in m_name.lower():
                    cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="low")

                def _call():
                    return client.models.generate_content(
                        model=m_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(**cfg_kwargs),
                    )

                resp = await asyncio.to_thread(_call)
                if resp and resp.text:
                    break
            except Exception:
                continue
        if not resp or not resp.text:
            return None
        data = json.loads(resp.text)
        units = data.get("units", [])
        if isinstance(units, list) and units:
            # Validate and clamp page bounds
            for idx, u in enumerate(units):
                u["unit_number"] = idx + 1
                u["page_start"] = max(1, min(page_count, int(u.get("page_start", 1))))
                u["page_end"] = max(u["page_start"], min(page_count, int(u.get("page_end", page_count))))
                topics = u.get("topics") or []
                if not topics:
                    u["topics"] = [
                        {
                            "title": u.get("title", f"Unit {idx+1}"),
                            "subtopics": [],
                            "page_start": u["page_start"],
                            "page_end": u["page_end"],
                        }
                    ]
                else:
                    for t in topics:
                        t["page_start"] = max(1, min(page_count, int(t.get("page_start", u["page_start"]))))
                        t["page_end"] = max(t["page_start"], min(page_count, int(t.get("page_end", u["page_end"]))))
                        t["subtopics"] = [str(s) for s in (t.get("subtopics") or [])][:12]
            return units
    except Exception:
        return None
    return None


def render_page_images(
    storage_key: str, page_numbers: list[int], max_pages: int = 3, dpi: int = 135
) -> list[tuple[int, bytes]]:
    """Render specific PDF pages on demand for Gemini multimodal diagram/scan explanation."""
    tmp_path = storage_service.download_to_temp_file(storage_key)
    rendered: list[tuple[int, bytes]] = []
    try:
        doc = fitz.open(tmp_path)
        for pg in page_numbers[:max_pages]:
            if 1 <= pg <= len(doc):
                pix = doc[pg - 1].get_pixmap(dpi=dpi)
                rendered.append((pg, pix.tobytes("png")))
        doc.close()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    return rendered


async def process_document_pipeline(document_id: str) -> None:
    """Background indexing pipeline: stream PDF, map complete structure, embed chunks."""
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Document).where(Document.id == document_id))
        doc = res.scalar_one_or_none()
        if not doc:
            return

        doc.status = "indexing"
        doc.error_message = None
        await db.commit()

        tmp_path = None
        try:
            tmp_path = await asyncio.to_thread(storage_service.download_to_temp_file, doc.storage_key)
            page_count, toc_entries, pages = await asyncio.to_thread(
                _extract_pages_streaming, tmp_path
            )
            doc.page_count = page_count
            doc.diagram_pages = [p.page_number for p in pages if p.has_diagram]
            doc.scanned_pages = [p.page_number for p in pages if p.is_scanned]

            # Build structure (AI-refined with heuristic contiguous fallback)
            structure = await _ai_refine_structure(doc.title, page_count, toc_entries, pages)
            if not structure:
                structure = _heuristic_structure(page_count, toc_entries, pages)

            # Clear any prior units/topics/chunks if re-indexing
            await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
            await db.execute(delete(DocumentTopic).where(DocumentTopic.document_id == doc.id))
            await db.execute(delete(DocumentUnit).where(DocumentUnit.document_id == doc.id))
            await db.flush()

            page_to_unit_topic: dict[int, tuple[str, str]] = {}
            topic_counter = 0

            for u_data in structure:
                unit = DocumentUnit(
                    document_id=doc.id,
                    unit_number=u_data["unit_number"],
                    title=str(u_data["title"])[:290],
                    page_start=u_data["page_start"],
                    page_end=u_data["page_end"],
                )
                db.add(unit)
                await db.flush()

                for t_data in u_data.get("topics", []):
                    t_start = t_data["page_start"]
                    t_end = t_data["page_end"]
                    has_diag = any(
                        p.has_diagram for p in pages[t_start - 1 : t_end]
                    )
                    has_tbl = any(
                        bool(p.tables_markdown) for p in pages[t_start - 1 : t_end]
                    )
                    topic = DocumentTopic(
                        document_id=doc.id,
                        unit_id=unit.id,
                        order_index=topic_counter,
                        title=str(t_data["title"])[:340],
                        subtopics=t_data.get("subtopics", []),
                        page_start=t_start,
                        page_end=t_end,
                        has_diagrams=has_diag,
                        has_tables=has_tbl,
                    )
                    db.add(topic)
                    await db.flush()
                    topic_counter += 1
                    for pg in range(t_start, t_end + 1):
                        page_to_unit_topic.setdefault(pg, (unit.id, topic.id))

            # Prepare chunks page by page
            chunk_records: list[DocumentChunk] = []
            chunk_texts: list[str] = []
            for idx, page in enumerate(pages):
                u_id, t_id = page_to_unit_topic.get(page.page_number, (None, None))
                page_parts = _chunk_page(page)
                for c_idx, part in enumerate(page_parts):
                    chunk_records.append(
                        DocumentChunk(
                            document_id=doc.id,
                            unit_id=u_id,
                            topic_id=t_id,
                            page_number=page.page_number,
                            chunk_index=c_idx,
                            content=part,
                            has_table=bool(page.tables_markdown),
                            has_diagram=page.has_diagram,
                            is_scanned=page.is_scanned,
                        )
                    )
                    chunk_texts.append(part)

                if (idx + 1) % 25 == 0:
                    doc.pages_indexed = idx + 1
                    await db.commit()

            # Embed chunks in batches
            embeddings = await embed_texts(chunk_texts)
            for rec, vec in zip(chunk_records, embeddings):
                rec.embedding = vec
                db.add(rec)

            doc.pages_indexed = page_count
            doc.status = "ready"
            doc.coverage_report = {
                "pages_indexed": page_count,
                "total_pages": page_count,
                "units_count": len(structure),
                "topics_count": topic_counter,
                "chunks_count": len(chunk_records),
                "diagram_pages_count": len(doc.diagram_pages),
                "scanned_pages_count": len(doc.scanned_pages),
                "used_toc": bool(toc_entries),
            }
            await db.commit()
        except Exception as exc:
            doc.status = "failed"
            doc.error_message = str(exc)[:1000]
            await db.commit()
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
