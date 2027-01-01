import html
import io
import re
from datetime import datetime, timezone
import fitz  # PyMuPDF
import markdown as md_lib


def sanitize_filename(name: str, fallback: str = "learnmate-study-note") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", (name or "").strip()).strip("_.")
    if not cleaned:
        cleaned = fallback
    return cleaned[:90] + ".pdf"


def _strip_unsupported_emojis(text: str) -> str:
    replacements = {
        "📄": "[From PDF]",
        "💡": "[Insight]",
        "🌍": "[Real-World]",
        "✓": "[Done]",
        "✅": "[Done]",
        "❌": "[X]",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    # Remove remaining surrogate/emoji plane chars so PDF fonts never render tofu boxes
    return re.sub(r"[\U00010000-\U0010FFFF]", "", text)


def build_formatted_pdf(
    *,
    title: str,
    feature_type: str,
    subject_name: str = "",
    topic_name: str = "",
    question: str | None = None,
    answer_markdown: str,
    generated_at: datetime | None = None,
    metadata: dict | None = None,
) -> bytes:
    """Render structured multi-page A4 PDF from Markdown study notes, tables, and diagrams."""
    dt = generated_at or datetime.now(timezone.utc)
    date_str = dt.strftime("%Y-%m-%d %H:%M UTC")

    clean_title = html.escape(_strip_unsupported_emojis(html.unescape(title)))
    clean_feature = html.escape(feature_type.replace("_", " ").title())
    clean_subject = html.escape(_strip_unsupported_emojis(html.unescape(subject_name or "General")))
    clean_topic = html.escape(_strip_unsupported_emojis(html.unescape(topic_name or title)))

    meta_parts = [f"Feature: {clean_feature}", f"Subject: {clean_subject}"]
    if topic_name:
        meta_parts.append(f"Topic: {clean_topic}")
    if metadata:
        if metadata.get("marks"):
            meta_parts.append(f"Marks: {html.escape(str(metadata['marks']))}")
        if metadata.get("language"):
            meta_parts.append(f"Language: {html.escape(str(metadata['language']))}")
    meta_parts.append(f"Generated: {date_str}")

    body_md = _strip_unsupported_emojis(html.unescape(answer_markdown or ""))
    body_html = md_lib.markdown(
        body_md,
        extensions=["tables", "fenced_code", "nl2br", "sane_lists"],
    )

    question_block = ""
    if question and question.strip():
        q_html = html.escape(_strip_unsupported_emojis(html.unescape(question.strip())))
        question_block = (
            f'<div class="qbox"><div class="qlabel">Student Question / Prompt</div>'
            f'<div>{q_html}</div></div>'
        )

    full_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{
    font-family: sans-serif;
    font-size: 10.5pt;
    line-height: 1.5;
    color: #0f172a;
  }}
  .banner {{
    background-color: #064e3b;
    color: #ffffff;
    padding: 10px 14px;
    border-radius: 6px;
    margin-bottom: 10px;
  }}
  .brand {{
    font-size: 8.5pt;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    color: #a7f3d0;
    margin-bottom: 2px;
  }}
  .doc-title {{
    font-size: 15pt;
    font-weight: bold;
    margin: 0;
  }}
  .meta {{
    font-size: 8.8pt;
    color: #475569;
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    padding: 6px 10px;
    border-radius: 4px;
    margin-bottom: 12px;
  }}
  .qbox {{
    background-color: #ecfdf5;
    border-left: 4px solid #059669;
    padding: 8px 12px;
    margin-bottom: 12px;
    font-size: 10pt;
  }}
  .qlabel {{
    font-size: 8.5pt;
    font-weight: bold;
    color: #065f46;
    text-transform: uppercase;
    margin-bottom: 3px;
  }}
  h1 {{
    font-size: 14pt;
    color: #064e3b;
    border-bottom: 1px solid #d1fae5;
    padding-bottom: 3px;
    margin-top: 14px;
    margin-bottom: 6px;
  }}
  h2 {{
    font-size: 12pt;
    color: #065f46;
    background-color: #ecfdf5;
    border-left: 3px solid #059669;
    padding: 4px 8px;
    margin-top: 12px;
    margin-bottom: 6px;
  }}
  h3 {{
    font-size: 10.8pt;
    color: #0f172a;
    margin-top: 10px;
    margin-bottom: 4px;
  }}
  p {{
    margin-top: 0;
    margin-bottom: 6px;
  }}
  ul, ol {{
    margin-top: 2px;
    margin-bottom: 8px;
    padding-left: 18px;
  }}
  li {{
    margin-bottom: 3px;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin-top: 8px;
    margin-bottom: 10px;
    font-size: 9.2pt;
  }}
  th, td {{
    border: 1px solid #cbd5e1;
    padding: 5px 7px;
    text-align: left;
  }}
  th {{
    background-color: #ecfdf5;
    color: #064e3b;
    font-weight: bold;
  }}
  pre {{
    font-family: monospace;
    font-size: 8.8pt;
    background-color: #f1f5f9;
    border: 1px solid #cbd5e1;
    padding: 8px;
    border-radius: 4px;
    white-space: pre-wrap;
    margin-top: 6px;
    margin-bottom: 8px;
  }}
  code {{
    font-family: monospace;
    font-size: 9pt;
    background-color: #f1f5f9;
    padding: 1px 3px;
  }}
</style>
</head>
<body>
  <div class="banner">
    <div class="brand">LearnMate AI &bull; Smart Learning &amp; Exam Study Export</div>
    <div class="doc-title">{clean_title}</div>
  </div>
  <div class="meta">{" &nbsp;|&nbsp; ".join(meta_parts)}</div>
  {question_block}
  <div class="content">{body_html}</div>
</body>
</html>"""

    bio = io.BytesIO()
    story = fitz.Story(html=full_html)
    writer = fitz.DocumentWriter(bio)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)

    more = True
    page_guard = 0
    while more and page_guard < 80:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev, None)
        writer.end_page()
        page_guard += 1

    writer.close()
    return bio.getvalue()
