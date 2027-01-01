from datetime import datetime
from typing import Any
from pydantic import BaseModel, EmailStr, Field


# --- Auth & Profile ---
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class StudentProfileUpdate(BaseModel):
    name: str | None = None
    university: str | None = None
    college: str | None = None
    department: str | None = None
    course: str | None = None
    regulation: str | None = None
    semester: str | None = None
    academic_year: str | None = None
    preferred_language: str | None = None


class StudentProfileOut(BaseModel):
    name: str
    university: str
    college: str
    department: str
    course: str
    regulation: str
    semester: str
    academic_year: str
    preferred_language: str

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    profile: StudentProfileOut | None = None

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Documents & Structure ---
class PresignUploadRequest(BaseModel):
    filename: str
    file_size_bytes: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=255)
    subject_name: str = ""


class CompletePresignedUploadRequest(BaseModel):
    document_id: str


class TopicOut(BaseModel):
    id: str
    unit_id: str
    order_index: int
    title: str
    subtopics: list[str]
    page_start: int
    page_end: int
    has_diagrams: bool
    has_tables: bool
    is_user_edited: bool
    progress_status: str = "not_started"

    model_config = {"from_attributes": True}


class UnitOut(BaseModel):
    id: str
    unit_number: int
    title: str
    page_start: int
    page_end: int
    topics: list[TopicOut] = []

    model_config = {"from_attributes": True}


class DocumentOut(BaseModel):
    id: str
    title: str
    subject_name: str
    original_filename: str
    file_size_bytes: int
    page_count: int
    storage_backend: str
    status: str
    error_message: str | None
    pages_indexed: int
    diagram_pages: list[int]
    scanned_pages: list[int]
    coverage_report: dict[str, Any]
    created_at: datetime
    completed_topics: int = 0
    total_topics: int = 0

    model_config = {"from_attributes": True}


class DocumentDetailOut(DocumentOut):
    units: list[UnitOut] = []


class TopicCreateRequest(BaseModel):
    unit_id: str
    title: str = Field(min_length=1, max_length=350)
    subtopics: list[str] = []
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)


class TopicUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=350)
    subtopics: list[str] | None = None
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    unit_id: str | None = None


class UnitCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)


class UnitUpdateRequest(BaseModel):
    title: str | None = None
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)


class TopicProgressUpdate(BaseModel):
    status: str = Field(pattern="^(not_started|in_progress|completed)$")
    notes: str | None = None


# --- Learning & AI ---
class FullSummaryRequest(BaseModel):
    language: str = "auto"
    force_refresh: bool = False


class TopicExplainRequest(BaseModel):
    topic_id: str
    language: str = "auto"
    include_examples: bool = True
    force_refresh: bool = False


class TopicSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    language: str = "auto"


class RealWorldExampleRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=300)
    domain: str = "auto"  # e.g. Banking System, Hospital Management, College Management, Online Shopping, Railway
    language: str = "auto"


class ChatRequest(BaseModel):
    session_id: str | None = None
    document_id: str | None = None
    message: str = Field(min_length=1, max_length=4000)
    language: str = "auto"


# --- Exam Prep ---
class DynamicExamAnswerRequest(BaseModel):
    document_id: str | None = None
    question: str = Field(min_length=2, max_length=1000)
    marks: int = Field(ge=1, le=100)
    language: str = "auto"
    style: str = "exam_oriented"  # exam_oriented | simple | detailed | comparison


class ImportantQuestionsRequest(BaseModel):
    document_id: str
    unit_id: str | None = None
    language: str = "auto"


class PyqSearchRequest(BaseModel):
    subject: str = Field(min_length=2, max_length=200)
    subject_code: str = ""
    university: str = ""
    college: str = ""
    department: str = ""
    regulation: str = ""
    semester: str = ""
    exam_year: str = ""
    document_id: str | None = None


class PdfExportRequest(BaseModel):
    title: str = Field(min_length=1, max_length=350)
    feature_type: str = "study_note"
    subject_name: str = ""
    topic_name: str = ""
    question: str | None = None
    answer_markdown: str = Field(min_length=1)
    metadata: dict[str, Any] = {}


class AnswerEvaluateRequest(BaseModel):
    document_id: str | None = None
    topic_name: str = ""
    question: str = Field(min_length=2, max_length=1000)
    marks_allocated: int = Field(ge=1, le=100, default=10)
    student_answer: str = Field(min_length=5, max_length=10000)
    language: str = "auto"


# --- Quizzes & Revision ---
class QuizGenerateRequest(BaseModel):
    document_id: str
    unit_id: str | None = None
    topic_id: str | None = None
    num_questions: int = Field(ge=3, le=20, default=5)
    language: str = "auto"


class QuizSubmitRequest(BaseModel):
    answers: dict[str, int]  # question_index (str) -> selected_option_index


class RevisionPlanRequest(BaseModel):
    document_id: str
    exam_date: str  # YYYY-MM-DD
    hours_per_day: int = Field(ge=1, le=16, default=4)
    language: str = "auto"


class RevisionPlanToggleRequest(BaseModel):
    item_id: str
