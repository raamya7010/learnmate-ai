import pytest
from unittest.mock import AsyncMock, patch
from tests.conftest import make_sample_pdf_bytes


@pytest.mark.asyncio
async def test_learning_exam_quizzes_and_pyq_honesty(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "learner@example.com", "password": "secret123", "full_name": "Karthik"},
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    pdf_bytes = make_sample_pdf_bytes(num_pages=4)
    up = await client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("dbms_unit1.pdf", pdf_bytes, "application/pdf")},
        data={"title": "DBMS Complete", "subject_name": "DBMS", "sync_index": "true"},
    )
    doc_id = up.json()["id"]
    detail = (await client.get(f"/api/documents/{doc_id}", headers=headers)).json()
    first_topic_id = detail["units"][0]["topics"][0]["id"]

    # Mock AI calls to test full learning, exam, quiz, evaluation & planner pipelines deterministically
    with (
        patch("app.routers.learning.generate_full_pdf_explanation", new=AsyncMock(return_value="## 📄 From Your PDF\nComplete summary [Page 1].")),
        patch("app.routers.learning.generate_topic_explanation", new=AsyncMock(return_value="## 📄 From Your PDF\nArchitecture explained [Page 2].\n\n## 💡 Simple Explanation & Real-World Examples\nCollege Management System.")),
        patch("app.routers.learning.generate_topic_search_answer", new=AsyncMock(return_value="## 📄 From Your PDF\nThree-schema architecture [Page 2].")),
        patch("app.routers.learning.generate_real_world_examples", new=AsyncMock(return_value="## 🌍 Additional Real-World Examples\nBanking System transaction example.")),
        patch("app.routers.exam_prep.generate_dynamic_marks_answer", new=AsyncMock(return_value="16-mark structured answer on Database Architecture [Page 2].")),
        patch("app.routers.exam_prep.evaluate_student_answer", new=AsyncMock(return_value={
            "score_awarded": 8.0,
            "max_marks": 10,
            "verdict": "Solid answer",
            "strengths": ["Clear definition"],
            "missing_concepts": ["Data independence"],
            "missed_keywords": ["Logical data independence"],
            "mistakes": [],
            "improvement_tips": ["Add a three-level diagram"],
            "improved_model_answer": "Full model answer...",
        })),
        patch("app.routers.quizzes.generate_quiz_questions", new=AsyncMock(return_value=[
            {
                "question": "Which level describes user views?",
                "options": ["External", "Internal", "Physical", "None"],
                "correct_index": 0,
                "explanation": "External schema defines user views [Page 2].",
                "topic_tag": "Database Architecture",
                "page_ref": 2,
            },
            {
                "question": "Which normal form removes partial dependency?",
                "options": ["1NF", "2NF", "3NF", "BCNF"],
                "correct_index": 1,
                "explanation": "2NF removes partial dependency [Page 4].",
                "topic_tag": "Normalization",
                "page_ref": 4,
            },
        ])),
        patch("app.routers.quizzes.generate_revision_plan", new=AsyncMock(return_value={
            "strategy_summary": "Focus on weak Normalization topic first.",
            "priority_weak_topics": ["Normalization"],
            "days": [{"day_number": 1, "date_label": "Day 1", "focus": "Normalization", "tasks": [{"id": "d1-t1", "title": "Revise 2NF & 3NF", "duration_mins": 60, "priority": "high", "pages": "4"}]}],
        })),
    ):
        # Full summary
        fs = await client.post(f"/api/learning/{doc_id}/full-summary", headers=headers, json={"language": "auto"})
        assert fs.status_code == 200
        assert "Complete summary" in fs.json()["content"]

        # Topic explanation + progress tracking
        exp = await client.post(
            f"/api/learning/{doc_id}/explain-topic",
            headers=headers,
            json={"topic_id": first_topic_id, "language": "Tanglish"},
        )
        assert exp.status_code == 200
        assert exp.json()["progress_status"] == "in_progress"

        # Mark completed & check next topic
        prog = await client.patch(
            f"/api/learning/topics/{first_topic_id}/progress",
            headers=headers,
            json={"status": "completed"},
        )
        assert prog.status_code == 200
        assert prog.json()["status"] == "completed"

        # Topic search & real-world examples
        srch = await client.post(
            f"/api/learning/{doc_id}/search-topic",
            headers=headers,
            json={"query": "Database Architecture"},
        )
        assert srch.status_code == 200
        assert 2 in srch.json()["cited_pages"]

        rw = await client.post(
            "/api/learning/real-world-examples",
            headers=headers,
            json={"topic": "Normalization", "domain": "Banking System"},
        )
        assert rw.status_code == 200

        # Arbitrary marks answer (16 marks)
        dyn = await client.post(
            "/api/exam/dynamic-answer",
            headers=headers,
            json={"document_id": doc_id, "question": "Explain Database Architecture", "marks": 16},
        )
        assert dyn.status_code == 200
        assert dyn.json()["marks"] == 16

        # PYQ Search without live search key must honestly report unverified (never fake PYQs)
        pyq = await client.post(
            "/api/exam/pyq-search",
            headers=headers,
            json={"subject": "DBMS", "university": "Anna University"},
        )
        assert pyq.status_code == 200
        assert pyq.json()["verified"] is False
        assert pyq.json()["papers"] == []

        # Answer evaluator
        ev = await client.post(
            "/api/exam/evaluate-answer",
            headers=headers,
            json={
                "document_id": doc_id,
                "topic_name": "Database Architecture",
                "question": "Explain 3-schema architecture",
                "marks_allocated": 10,
                "student_answer": "External, conceptual, and internal levels separate user views from storage.",
            },
        )
        assert ev.status_code == 200
        assert ev.json()["score_awarded"] == 8.0

        # Quiz generate & submit (1 right, 1 wrong -> Normalization detected as weak topic)
        qz = await client.post(
            "/api/quizzes/generate",
            headers=headers,
            json={"document_id": doc_id, "num_questions": 5},
        )
        assert qz.status_code == 200
        quiz_id = qz.json()["id"]

        sub = await client.post(
            f"/api/quizzes/{quiz_id}/submit",
            headers=headers,
            json={"answers": {"0": 0, "1": 0}},
        )
        assert sub.status_code == 200
        assert sub.json()["score"] == 1
        assert "Normalization" in sub.json()["weak_topics"]

        # Revision plan + toggle
        plan = await client.post(
            "/api/quizzes/revision-plan",
            headers=headers,
            json={"document_id": doc_id, "exam_date": "2026-12-25", "hours_per_day": 4},
        )
        assert plan.status_code == 200
        plan_id = plan.json()["id"]
        tog = await client.patch(
            f"/api/quizzes/revision-plans/{plan_id}/toggle",
            headers=headers,
            json={"item_id": "d1-t1"},
        )
        assert tog.status_code == 200
        assert "d1-t1" in tog.json()["completed_items"]

        # Dashboard reflects progress & weak topics
        dash = await client.get("/api/dashboard", headers=headers)
        assert dash.status_code == 200
        djson = dash.json()
        assert djson["total_documents"] == 1
        assert djson["completed_topics"] >= 1
        assert djson["quizzes_taken"] == 1
        assert any(w["topic"] == "Normalization" for w in djson["weak_topics"])


@pytest.mark.asyncio
async def test_chat_history_persistence_and_listing(client):
    import json

    reg = await client.post(
        "/api/auth/register",
        json={"email": "chathist@example.com", "password": "secret123", "full_name": "Chat Tester"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    pdf_bytes = make_sample_pdf_bytes(num_pages=2)
    up = await client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("chat_notes.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Chat Notes", "subject_name": "DBMS", "sync_index": "true"},
    )
    doc_id = up.json()["id"]

    async def fake_stream(*args, **kwargs):
        yield "Three-schema architecture separates "
        yield "External, Conceptual, and Internal levels [Page 2]."

    with patch("app.routers.chat.stream_chat_answer", side_effect=fake_stream):
        resp = await client.post(
            "/api/chat/stream",
            headers=headers,
            json={"document_id": doc_id, "message": "Explain Database Architecture", "language": "English"},
        )
        assert resp.status_code == 200
        session_id = None
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                ev = json.loads(line[5:].strip())
                if ev.get("type") == "meta":
                    session_id = ev.get("session_id")
        assert session_id

    # Verify session appears in /api/chat/sessions filtered by document_id and unfiltered
    sess_list = await client.get(f"/api/chat/sessions?document_id={doc_id}", headers=headers)
    assert sess_list.status_code == 200
    sessions = sess_list.json()
    assert len(sessions) == 1
    assert sessions[0]["id"] == session_id
    assert "Explain Database Architecture" in sessions[0]["title"]

    # Verify full conversation (user question + AI answer) is retrieved
    detail = await client.get(f"/api/chat/sessions/{session_id}", headers=headers)
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[0]["content"] == "Explain Database Architecture"
    assert msgs[1]["role"] == "assistant"
    assert "Three-schema architecture" in msgs[1]["content"]

    # Delete session
    del_resp = await client.delete(f"/api/chat/sessions/{session_id}", headers=headers)
    assert del_resp.status_code == 200
    after = await client.get(f"/api/chat/sessions?document_id={doc_id}", headers=headers)
    assert after.json() == []
