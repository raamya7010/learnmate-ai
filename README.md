# LearnMate AI

**Upload Your PDF • Understand Every Topic • Prepare for Exams • Learn Smarter.**

LearnMate AI is a full-stack Generative AI-powered educational SaaS platform built for college students to deeply understand subject textbooks/notes and prepare effectively for semester examinations.

---

## Core Features

- **Private PDF Upload & Complete Understanding:**
  - Stores uploaded PDFs in **private Backblaze B2 buckets** (S3-compatible pre-signed & owner-verified access—never public URLs).
  - Streams PDFs page-by-page using **PyMuPDF (`fitz`)** & **`pdfplumber`** to extract text, Markdown tables, headings, and flag diagram/scanned pages.
  - Builds a contiguous **Unit → Chapter → Topic → Subtopic** outline with exact page numbers, plus an interactive **Structure Editor** so students can review, edit, or add missing topics.
- **Full PDF & Deep Topic-by-Topic Learning:**
  - Complete unit-by-unit document summaries, detailed sequential topic explanations (with on-demand multimodal vision for diagrams & scanned pages), and persistent resume tracking (**Continue Next Topic**).
  - Individual topic search across the complete PDF with clickable `[Page X]` citations and strict separation between **From Your PDF** and **Additional Explanation & Real-World Examples**.
- **Real-World Practical Scenarios:**
  - Domain-grounded industry examples (College Management, Banking, Hospital, Online Shopping, Railway Reservation systems) clearly labeled separately from original PDF text.
- **Multilingual & Tanglish AI Chat + Voice Assistant:**
  - Real-time Server-Sent Events (SSE) chat that auto-detects **English, Tamil, Tanglish, Hindi, Malayalam, Telugu**, and more, understands natural student intent (simple, step-by-step, comparison, example, summary, marks-based), and supports browser Voice input/read-aloud.
- **Semester Exam Preparation Hub:**
  - **Dynamic Marks Answers:** Request any marks (`2`, `5`, `6`, `10`, `13`, `16`, etc.) with dynamically scaled length, structure, and diagrams.
  - **Genuine PYQ Finder:** Searches verified university question paper sources via Gemini Search Grounding (when enabled) or Tavily Web Search—displaying year + source URLs and never fabricating fake PYQs.
  - **Important Questions & Quick Revision Sheets**, **AI Answer Evaluator** (missing concepts, missed keywords, mistakes, model answer), **AI Practice Quizzes**, **Weak Topic Detector**, **Last-Minute Exam Revision Planner**, **YouTube Recommendations**, and a **Study Progress Dashboard**.

---

## Technology Stack

- **Frontend:** Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, Lucide Icons, `react-markdown`, `remark-gfm`, `rehype-katex`
- **Backend:** Python 3.12+, FastAPI, Uvicorn, SQLAlchemy (Async), Pydantic
- **PDF & RAG:** PyMuPDF (`fitz`), `pdfplumber`, `pgvector` (PostgreSQL vector similarity + keyword hybrid retrieval)
- **Generative AI:** Google Gemini API (`google-genai` SDK: `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-embedding-2`)
- **Database:** Neon Serverless PostgreSQL + `pgvector` (no 30-day expiration)
- **Private Storage:** Backblaze B2 Private Bucket (`boto3` S3-compatible)
- **Deployment:** Vercel (Frontend) + Render Web Service (Backend)

---

## Local Setup Instructions

### 1. Backend Setup
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your GEMINI_API_KEY (and optional DATABASE_URL / B2 / YOUTUBE_API_KEY)
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup
```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```
Open `http://localhost:3000`.

### 3. Running Backend Tests
```bash
cd backend
pytest -v
```

---

## Environment Variables & Security

- **Never commit `.env`, `.env.local`, or API keys.** All secrets are excluded via `.gitignore`.
- `GEMINI_API_KEY`: Required for AI explanations, embeddings, chat, quizzes, and evaluation.
- `DATABASE_URL`: Neon PostgreSQL connection string (`postgresql+asyncpg://...`) in production; defaults to local SQLite for quick dev/testing.
- `STORAGE_BACKEND`: Set to `b2` with `B2_ENDPOINT_URL`, `B2_REGION`, `B2_BUCKET_NAME`, `B2_KEY_ID`, `B2_APPLICATION_KEY` for private production PDFs.
- `YOUTUBE_API_KEY` & `TAVILY_API_KEY`: Optional free-tier keys for YouTube video recommendations and live PYQ web search.
