import hashlib
from unittest.mock import AsyncMock, MagicMock, patch
import fitz
import pytest

from tests.conftest import make_sample_pdf_bytes


def make_multipage_cloud_pdf_bytes() -> bytes:
    """Create a 4-page Cloud Computing PDF with distinct concepts on every page."""
    doc = fitz.open()
    pages = [
        ("UNIT I CLOUD INTRODUCTION", "Page1Term: NIST Cloud Definition, IaaS, PaaS, SaaS service models and deployment models."),
        ("UNIT II VIRTUALIZATION", "Page2Term: Type-1 Bare-Metal Hypervisor vs Type-2 Hosted Hypervisor, KVM and Xen isolation."),
        ("UNIT III CLOUD ARCHITECTURE", "Page3Term: Docker Containers, Kubernetes Pods, MapReduce distributed batch scheduling."),
        ("UNIT IV CLOUD SECURITY", "Page4Term: IAM Identity Federation, OAuth2 zero-trust, KMS envelope encryption at rest."),
    ]
    for idx, (heading, body) in enumerate(pages, start=1):
        p = doc.new_page()
        p.insert_text((50, 70), f"{heading} (Page {idx})", fontsize=15)
        p.insert_text((50, 120), (body + " ") * 18, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.mark.asyncio
async def test_multipage_balanced_chunk_retrieval_fixes_page1_bias(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "cloud@example.com", "password": "secret123", "full_name": "Priya"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    pdf_bytes = make_multipage_cloud_pdf_bytes()
    up = await client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("cloud_4page.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Cloud Computing 4P", "subject_name": "Cloud Computing", "sync_index": "true"},
    )
    assert up.status_code in (200, 201)
    doc_id = up.json()["id"]

    from app.database import AsyncSessionLocal
    from app.services.rag_service import get_all_document_chunks_balanced, get_pages_chunks

    async with AsyncSessionLocal() as db:
        # Tight max_chars budget should still include chunks from all 4 pages evenly
        paged = await get_pages_chunks(db, doc_id, 1, 4, max_chars=2400)
        balanced = await get_all_document_chunks_balanced(db, doc_id, max_chars=2400)

    paged_pages = {c.page_number for c in paged}
    balanced_pages = {c.page_number for c in balanced}
    assert paged_pages == {1, 2, 3, 4}, f"Expected all 4 pages, got {paged_pages}"
    assert balanced_pages == {1, 2, 3, 4}, f"Expected all 4 pages, got {balanced_pages}"


@pytest.mark.asyncio
async def test_unified_history_pdf_export_ownership_and_pdf_switching(client):
    # Register two users for ownership isolation testing
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "hist_owner@example.com", "password": "secret123", "full_name": "Anitha"},
    )
    owner_headers = {"Authorization": f"Bearer {r1.json()['access_token']}"}

    r2 = await client.post(
        "/api/auth/register",
        json={"email": "hist_other@example.com", "password": "secret123", "full_name": "Vikram"},
    )
    other_headers = {"Authorization": f"Bearer {r2.json()['access_token']}"}

    # Upload 2 distinct PDFs to verify My PDFs persistence & document_id scoping
    pdf1 = make_sample_pdf_bytes(num_pages=2)
    pdf2 = make_multipage_cloud_pdf_bytes()
    up1 = await client.post(
        "/api/documents/upload",
        headers=owner_headers,
        files={"file": ("dbms.pdf", pdf1, "application/pdf")},
        data={"title": "DBMS Notes", "subject_name": "DBMS", "sync_index": "true"},
    )
    up2 = await client.post(
        "/api/documents/upload",
        headers=owner_headers,
        files={"file": ("cloud.pdf", pdf2, "application/pdf")},
        data={"title": "Cloud Notes", "subject_name": "Cloud", "sync_index": "true"},
    )
    doc1_id = up1.json()["id"]
    doc2_id = up2.json()["id"]

    # Persistent My PDFs library retains both PDFs
    docs_list = (await client.get("/api/documents", headers=owner_headers)).json()
    assert {d["id"] for d in docs_list} >= {doc1_id, doc2_id}

    detail1 = (await client.get(f"/api/documents/{doc1_id}", headers=owner_headers)).json()
    topic1_id = detail1["units"][0]["topics"][0]["id"]

    with (
        patch(
            "app.routers.learning.generate_full_pdf_explanation",
            new=AsyncMock(return_value="## Summary\n| Topic | Page |\n| --- | --- |\n| DBMS | 1 |"),
        ),
        patch(
            "app.routers.learning.generate_topic_explanation",
            new=AsyncMock(return_value="## Topic Deep Dive\nRelational model details [Page 1]."),
        ),
        patch(
            "app.routers.exam_prep.generate_dynamic_marks_answer",
            new=AsyncMock(return_value="### 6-Mark Answer\nVirtualization isolates workloads [Page 2]."),
        ),
        patch(
            "app.routers.exam_prep.generate_important_questions_and_revision",
            new=AsyncMock(return_value="## Important Questions\n1. Explain Hypervisors (16M) [Page 2]."),
        ),
        patch(
            "app.routers.exam_prep.evaluate_student_answer",
            new=AsyncMock(return_value={
                "score_awarded": 5.5,
                "max_marks": 6,
                "verdict": "Good coverage",
                "strengths": ["Clear structure"],
                "missing_concepts": ["Envelope encryption"],
                "missed_keywords": ["KMS"],
                "mistakes": [],
                "improvement_tips": ["Cite Page 4"],
                "improved_model_answer": "Full improved model answer with KMS.",
            }),
        ),
    ):
        await client.post(f"/api/learning/{doc1_id}/full-summary", headers=owner_headers, json={"language": "English"})
        # Call full-summary again to verify SHA-256 deduplication in LearningHistory
        await client.post(f"/api/learning/{doc1_id}/full-summary", headers=owner_headers, json={"language": "English"})
        await client.post(
            f"/api/learning/{doc1_id}/explain-topic",
            headers=owner_headers,
            json={"topic_id": topic1_id, "language": "English"},
        )
        await client.post(
            "/api/exam/dynamic-answer",
            headers=owner_headers,
            json={"document_id": doc2_id, "question": "Explain Virtualization", "marks": 6, "language": "English"},
        )
        await client.post(
            "/api/exam/important-questions",
            headers=owner_headers,
            json={"document_id": doc2_id, "language": "English"},
        )
        await client.post(
            "/api/exam/evaluate-answer",
            headers=owner_headers,
            json={
                "document_id": doc2_id,
                "topic_name": "Cloud Security",
                "question": "Explain Cloud Security",
                "marks_allocated": 6,
                "student_answer": "IAM handles access.",
                "language": "English",
            },
        )

    # All PDFs history
    all_hist = (await client.get("/api/history", headers=owner_headers)).json()
    full_summary_entries = [h for h in all_hist if h["feature_type"] == "full_summary" and h["document_id"] == doc1_id]
    assert len(full_summary_entries) == 1, "Duplicate full_summary record was created!"
    assert {h["feature_type"] for h in all_hist} >= {
        "full_summary",
        "topic_deep_dive",
        "marks_answer",
        "important_questions",
        "answer_evaluation",
    }

    # This PDF filter strictly separates doc1 vs doc2
    doc2_hist = (await client.get(f"/api/history?document_id={doc2_id}", headers=owner_headers)).json()
    assert all(h["document_id"] == doc2_id for h in doc2_hist)
    assert any(h["feature_type"] == "marks_answer" for h in doc2_hist)

    target_id = doc2_hist[0]["id"]

    # Reopen detail
    detail = await client.get(f"/api/history/{target_id}", headers=owner_headers)
    assert detail.status_code == 200
    assert detail.json()["answer_markdown"]

    # Download formatted PDF from saved history item
    pdf_resp = await client.get(f"/api/history/{target_id}/pdf", headers=owner_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content[:5] == b"%PDF-"

    # Direct stateless PDF export endpoint
    export_resp = await client.post(
        "/api/history/export-pdf",
        headers=owner_headers,
        json={
            "title": "6-Mark Answer",
            "feature_type": "marks_answer",
            "subject_name": "Cloud Computing",
            "topic_name": "Virtualization",
            "question": "Explain Hypervisors",
            "answer_markdown": "## Definition\nHypervisor.\n\n| Type | Example |\n| --- | --- |\n| Type 1 | KVM |",
        },
    )
    assert export_resp.status_code == 200
    assert export_resp.content[:5] == b"%PDF-"

    # Cross-user access blocked
    assert (await client.get("/api/history", headers=other_headers)).json() == []
    assert (await client.get(f"/api/history/{target_id}", headers=other_headers)).status_code == 404
    assert (await client.get(f"/api/history/{target_id}/pdf", headers=other_headers)).status_code == 404
    assert (await client.delete(f"/api/history/{target_id}", headers=other_headers)).status_code == 404

    # Owner delete works
    assert (await client.delete(f"/api/history/{target_id}", headers=owner_headers)).status_code == 200
    assert (await client.get(f"/api/history/{target_id}", headers=owner_headers)).status_code == 404


@pytest.mark.asyncio
async def test_quiz_completion_html_entity_fix_and_plan_pdf_export(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "quizhist@example.com", "password": "secret123", "full_name": "Surya"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    up = await client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("db.pdf", make_sample_pdf_bytes(num_pages=2), "application/pdf")},
        data={"title": "DBMS", "subject_name": "DBMS", "sync_index": "true"},
    )
    doc_id = up.json()["id"]

    with (
        patch(
            "app.routers.quizzes.generate_quiz_questions",
            new=AsyncMock(
                return_value=[
                    {
                        "question": "What &amp; how is BCNF&#x3f;",
                        "options": ["Strict 3NF", "1NF", "2NF", "None"],
                        "correct_index": 0,
                        "explanation": "BCNF tightens 3NF.",
                        "topic_tag": "Normalization",
                        "page_ref": 2,
                    }
                ]
            ),
        ),
        patch(
            "app.routers.quizzes.generate_revision_plan",
            new=AsyncMock(
                return_value={
                    "strategy_summary": "Spend &#x36;0m per unit.",
                    "priority_weak_topics": ["Normalization"],
                    "days": [
                        {
                            "day_number": 1,
                            "date_label": "Day 1",
                            "focus": "Core",
                            "tasks": [
                                {
                                    "id": "t1",
                                    "title": "Revise for &#x36;0m &#x26; practice",
                                    "duration_mins": 60,
                                    "priority": "high",
                                    "pages": "1-2",
                                }
                            ],
                        }
                    ],
                }
            ),
        ),
    ):
        gen_q = await client.post(
            "/api/quizzes/generate",
            headers=headers,
            json={"document_id": doc_id, "num_questions": 3, "language": "English"},
        )
        assert gen_q.status_code == 200
        quiz_id = gen_q.json()["id"]

        # Unfinished quiz must NOT appear in completed attempts history
        before_submit = (await client.get(f"/api/quizzes?document_id={doc_id}", headers=headers)).json()
        assert before_submit["attempts"] == []

        # Submit completes quiz and saves attempt
        sub = await client.post(
            f"/api/quizzes/{quiz_id}/submit",
            headers=headers,
            json={"answers": {"0": 0}},
        )
        assert sub.status_code == 200
        attempt_id = sub.json()["attempt_id"]

        after_submit = (await client.get(f"/api/quizzes?document_id={doc_id}", headers=headers)).json()
        assert len(after_submit["attempts"]) == 1
        assert after_submit["attempts"][0]["id"] == attempt_id

        attempt_detail = await client.get(f"/api/quizzes/attempts/{attempt_id}", headers=headers)
        assert attempt_detail.status_code == 200
        assert attempt_detail.json()["score"] == 1

        attempt_pdf = await client.get(f"/api/quizzes/attempts/{attempt_id}/pdf", headers=headers)
        assert attempt_pdf.status_code == 200
        assert attempt_pdf.content[:5] == b"%PDF-"

        # Revision plan creation & PDF export
        plan_resp = await client.post(
            "/api/quizzes/revision-plan",
            headers=headers,
            json={"document_id": doc_id, "exam_date": "2027-02-01", "hours_per_day": 3, "language": "English"},
        )
        assert plan_resp.status_code == 200
        plan_id = plan_resp.json()["id"]

        plan_pdf = await client.get(f"/api/quizzes/revision-plans/{plan_id}/pdf", headers=headers)
        assert plan_pdf.status_code == 200
        assert plan_pdf.content[:5] == b"%PDF-"

        # Delete plan & attempt
        assert (await client.delete(f"/api/quizzes/attempts/{attempt_id}", headers=headers)).status_code == 200
        assert (await client.delete(f"/api/quizzes/revision-plans/{plan_id}", headers=headers)).status_code == 200

    # Verify AI _unescape_obj utility decodes HTML entities like &#x36;0m -> 60m
    from app.services.ai_service import _unescape_obj

    decoded = _unescape_obj({"summary": "Spend &#x36;0m &amp; revise", "nested": [{"x": "&#39;hi&#39;"}]})
    assert decoded["summary"] == "Spend 60m & revise"
    assert decoded["nested"][0]["x"] == "'hi'"


@pytest.mark.asyncio
async def test_pyq_official_classification_ssrf_and_youtube_unescaping():
    from app.database import AsyncSessionLocal
    from app.services.pyq_service import download_external_pyq_pdf, search_genuine_pyqs
    from app.services.youtube_service import recommend_youtube_videos

    # SSRF guard on /pyq-download helper
    with pytest.raises(ValueError):
        await download_external_pyq_pdf("http://127.0.0.1/secret.pdf")
    with pytest.raises(ValueError):
        await download_external_pyq_pdf("http://169.254.169.254/latest/meta-data")

    # Mocked Tavily PYQ response classifying official .edu.in vs third-party .com
    tavily_mock_resp = MagicMock()
    tavily_mock_resp.status_code = 200
    tavily_mock_resp.json.return_value = {
        "results": [
            {
                "title": "Anna University CCS335 Cloud Computing 2024 Question Paper",
                "url": "https://annauniv.edu/papers/ccs335_2024.pdf",
                "content": "Anna University End Semester Exam May 2024 CCS335 Cloud Computing",
            },
            {
                "title": "Cloud Computing Notes & PYQ Archive",
                "url": "https://thirdpartynotes.com/ccs335-pyq",
                "content": "Previous year questions mirror",
            },
        ]
    }
    mock_http_pyq = AsyncMock()
    mock_http_pyq.post = AsyncMock(return_value=tavily_mock_resp)
    mock_http_cm = AsyncMock()
    mock_http_cm.__aenter__.return_value = mock_http_pyq
    mock_http_cm.__aexit__.return_value = False

    async with AsyncSessionLocal() as db:
        with (
            patch("app.services.pyq_service.settings.TAVILY_API_KEY", "fake-tavily-key"),
            patch("app.services.pyq_service.settings.GEMINI_SEARCH_GROUNDING_ENABLED", False),
            patch("app.services.pyq_service.settings.GEMINI_API_KEY", ""),
            patch("app.services.pyq_service.httpx.AsyncClient", return_value=mock_http_cm),
        ):
            pyq_res = await search_genuine_pyqs(
                db=db,
                subject="Cloud Computing",
                subject_code="CCS335",
                university="Anna University",
                college="CEG",
                department="CSE",
                regulation="R2021",
                semester="6",
                exam_year="2024",
            )

    assert pyq_res["verified"] is True
    assert len(pyq_res["papers"]) == 2
    assert pyq_res["papers"][0]["source_type"] == "official_university"
    assert pyq_res["papers"][0]["is_pdf"] is True
    assert pyq_res["papers"][1]["source_type"] == "third_party"

    # Mocked YouTube API response verifying HTML unescaping, dedup, and #shorts filtering
    yt_mock_resp = MagicMock()
    yt_mock_resp.status_code = 200
    yt_mock_resp.json.return_value = {
        "items": [
            {
                "id": {"videoId": "vid1"},
                "snippet": {
                    "title": "DBMS Normalization &amp; BCNF &#39;Complete&#39;",
                    "channelTitle": "Gate &amp; Tech",
                    "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/vid1/mqdefault.jpg"}},
                },
            },
            {
                "id": {"videoId": "vid2"},
                "snippet": {
                    "title": "DBMS Normalization &amp; BCNF &#39;Complete&#39;",  # duplicate title
                    "channelTitle": "Mirror Channel",
                    "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/vid2/mqdefault.jpg"}},
                },
            },
            {
                "id": {"videoId": "vid3"},
                "snippet": {
                    "title": "Quick BCNF tip #shorts",
                    "channelTitle": "ShortsMaker",
                    "thumbnails": {},
                },
            },
        ]
    }
    mock_http_yt = AsyncMock()
    mock_http_yt.get = AsyncMock(return_value=yt_mock_resp)
    mock_yt_cm = AsyncMock()
    mock_yt_cm.__aenter__.return_value = mock_http_yt
    mock_yt_cm.__aexit__.return_value = False

    async with AsyncSessionLocal() as db:
        with (
            patch("app.services.youtube_service.settings.YOUTUBE_API_KEY", "fake-yt-key"),
            patch("app.services.youtube_service.httpx.AsyncClient", return_value=mock_yt_cm),
        ):
            yt_res = await recommend_youtube_videos(db=db, subject="DBMS", topic="Normalization")

    assert yt_res["configured"] is True
    assert len(yt_res["videos"]) == 1
    assert yt_res["videos"][0]["title"] == "DBMS Normalization & BCNF 'Complete'"
    assert yt_res["videos"][0]["channel"] == "Gate & Tech"
    assert len(yt_res["quick_search_links"]) >= 2


@pytest.mark.asyncio
async def test_dynamic_marks_prompt_strictness_check():
    """Verify generate_dynamic_marks_answer enforces exact marks without unrelated buckets."""
    from app.services.ai_service import generate_dynamic_marks_answer

    captured = {}

    async def fake_generate(contents, system_instruction, temperature=0.3, **kwargs):
        captured["prompt"] = contents
        captured["system"] = system_instruction
        return "## 6-Mark Answer\nFocused answer."

    with patch("app.services.ai_service.generate_content_with_fallback", side_effect=fake_generate):
        ans = await generate_dynamic_marks_answer(
            question="Explain Virtualization",
            marks=6,
            style="exam_oriented",
            pdf_context="Type 1 and Type 2 hypervisors [Page 2].",
            doc_title="Cloud Computing",
            profile_summary="College Student",
            language="English",
        )

    assert "Focused answer" in ans
    assert "6 marks" in captured["system"].lower()
    assert "do not split" in captured["system"].lower()
