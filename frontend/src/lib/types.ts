export interface StudentProfile {
  name: string;
  university: string;
  college: string;
  department: string;
  course: string;
  regulation: string;
  semester: string;
  academic_year: string;
  preferred_language: string;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  profile: StudentProfile | null;
}

export interface TopicItem {
  id: string;
  unit_id: string;
  order_index: number;
  title: string;
  subtopics: string[];
  page_start: number;
  page_end: number;
  has_diagrams: boolean;
  has_tables: boolean;
  is_user_edited: boolean;
  progress_status: "not_started" | "in_progress" | "completed";
}

export interface UnitItem {
  id: string;
  unit_number: number;
  title: string;
  page_start: number;
  page_end: number;
  topics: TopicItem[];
}

export interface DocumentItem {
  id: string;
  title: string;
  subject_name: string;
  original_filename: string;
  file_size_bytes: number;
  page_count: number;
  storage_backend: string;
  status: "pending" | "indexing" | "ready" | "failed";
  error_message: string | null;
  pages_indexed: number;
  diagram_pages: number[];
  scanned_pages: number[];
  coverage_report: {
    pages_indexed?: number;
    total_pages?: number;
    units_count?: number;
    topics_count?: number;
    chunks_count?: number;
    diagram_pages_count?: number;
    scanned_pages_count?: number;
    used_toc?: boolean;
  };
  created_at: string;
  completed_topics: number;
  total_topics: number;
}

export interface DocumentDetail extends DocumentItem {
  units: UnitItem[];
}

export interface DashboardData {
  total_documents: number;
  total_topics: number;
  completed_topics: number;
  in_progress_topics: number;
  overall_progress_pct: number;
  quizzes_taken: number;
  average_quiz_score: number;
  weak_topics: { topic: string; occurrences: number }[];
  continue_learning: {
    document_id: string;
    document_title: string;
    topic_id: string;
    topic_title: string;
    page_start: number;
    page_end: number;
  } | null;
  subjects: {
    document_id: string;
    title: string;
    subject_name: string;
    status: string;
    page_count: number;
    total_topics: number;
    completed_topics: number;
    progress_pct: number;
  }[];
  recent_quizzes: {
    id: string;
    quiz_id: string;
    score: number;
    total_questions: number;
    percentage: number;
    created_at: string;
  }[];
}

export interface ChatMessageItem {
  id?: string;
  role: "user" | "assistant";
  content: string;
  detected_language?: string;
  intent?: string;
  citations?: number[];
  created_at?: string;
}

export interface ChatSessionItem {
  id: string;
  document_id: string | null;
  title: string;
  preferred_language: string;
  created_at?: string;
  updated_at: string;
}

export type LearningFeatureType =
  | "topic_deep_dive"
  | "full_summary"
  | "marks_answer"
  | "important_questions"
  | "quick_revision"
  | "topic_search"
  | "real_world_examples"
  | "answer_evaluation";

export interface LearningHistoryItem {
  id: string;
  document_id: string | null;
  feature_type: LearningFeatureType;
  title: string;
  document_title: string;
  subject_name: string;
  topic_name: string;
  question: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface LearningHistoryDetail extends LearningHistoryItem {
  answer_markdown: string;
}
