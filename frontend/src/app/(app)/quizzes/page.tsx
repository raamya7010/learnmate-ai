"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Calendar,
  CheckCircle2,
  CheckSquare,
  Clock,
  Download,
  History,
  Loader2,
  Square,
  Target,
  Trash2,
  Trophy,
  XCircle,
} from "lucide-react";
import { apiFetch, decodeHtmlEntities, downloadAuthenticatedPdf, formatRelativeDate } from "@/lib/api";
import { DocumentItem } from "@/lib/types";
import PlusPdfPicker from "@/components/PlusPdfPicker";

interface QuizQuestion {
  index: number;
  question: string;
  options: string[];
  topic_tag: string;
  page_ref: number;
}

interface QuizResultFeedback {
  index: number;
  question: string;
  selected_index: number;
  correct_index: number;
  is_correct: boolean;
  explanation: string;
  topic_tag: string;
  page_ref: number;
}

interface QuizAttemptSummary {
  id: string;
  quiz_id: string;
  quiz_title: string;
  document_id: string;
  document_title: string;
  score: number;
  total_questions: number;
  percentage: number;
  weak_topics: string[];
  created_at: string;
}

interface RevisionPlanData {
  id: string;
  document_id?: string;
  exam_date: string;
  created_at?: string;
  completed_items: string[];
  plan: {
    strategy_summary: string;
    priority_weak_topics: string[];
    days: {
      day_number: number;
      date_label: string;
      focus: string;
      tasks: {
        id: string;
        title: string;
        duration_mins: number;
        priority: string;
        pages: string;
      }[];
    }[];
  };
}

export default function QuizzesAndPlannerPage() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState("");
  const [overrideDoc, setOverrideDoc] = useState<DocumentItem | null>(null);
  const [numQ, setNumQ] = useState(5);
  const [language, setLanguage] = useState("auto");

  // Active Quiz
  const [quiz, setQuiz] = useState<{
    id: string;
    title: string;
    questions: QuizQuestion[];
  } | null>(null);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [quizResult, setQuizResult] = useState<{
    attempt_id?: string;
    title?: string;
    score: number;
    total_questions: number;
    percentage: number;
    weak_topics: string[];
    feedback: QuizResultFeedback[];
  } | null>(null);
  const [quizBusy, setQuizBusy] = useState(false);

  // Quiz History
  const [quizHistory, setQuizHistory] = useState<QuizAttemptSummary[]>([]);
  const [showQuizHistory, setShowQuizHistory] = useState(false);
  const [quizScope, setQuizScope] = useState<"doc" | "all">("doc");

  // Revision Planner
  const [examDate, setExamDate] = useState(() => {
    const d = new Date(Date.now() + 5 * 86400000);
    return d.toISOString().slice(0, 10);
  });
  const [hoursPerDay, setHoursPerDay] = useState(4);
  const [activePlan, setActivePlan] = useState<RevisionPlanData | null>(null);
  const [planHistory, setPlanHistory] = useState<RevisionPlanData[]>([]);
  const [showPlanHistory, setShowPlanHistory] = useState(false);
  const [planScope, setPlanScope] = useState<"doc" | "all">("doc");
  const [planBusy, setPlanBusy] = useState(false);
  const [err, setErr] = useState("");

  const effectiveDocId = overrideDoc?.id || selectedDocId;
  const effectiveDocTitle =
    overrideDoc?.title || docs.find((d) => d.id === selectedDocId)?.title || "Subject";

  useEffect(() => {
    apiFetch<DocumentItem[]>("/api/documents")
      .then((list) => {
        const ready = list.filter((d) => d.status === "ready");
        setDocs(ready);
        if (ready[0]) {
          setSelectedDocId(ready[0].id);
        }
      })
      .catch(() => {});
  }, []);

  const loadQuizHistory = useCallback(async () => {
    try {
      const qs =
        quizScope === "doc" && effectiveDocId
          ? `?document_id=${encodeURIComponent(effectiveDocId)}`
          : "";
      const res = await apiFetch<{ attempts: QuizAttemptSummary[] }>(`/api/quizzes${qs}`);
      setQuizHistory(res.attempts || []);
    } catch {
      // non-fatal
    }
  }, [effectiveDocId, quizScope]);

  const loadPlanHistory = useCallback(async () => {
    try {
      const qs =
        planScope === "doc" && effectiveDocId
          ? `?document_id=${encodeURIComponent(effectiveDocId)}`
          : "";
      const plans = await apiFetch<RevisionPlanData[]>(`/api/quizzes/revision-plans${qs}`);
      setPlanHistory(plans || []);
      if (effectiveDocId) {
        const forCurrent = plans.find((p) => p.document_id === effectiveDocId) || plans[0] || null;
        setActivePlan((prev) =>
          prev && plans.some((p) => p.id === prev.id) ? prev : forCurrent
        );
      } else {
        setActivePlan(plans[0] || null);
      }
    } catch {
      // non-fatal
    }
  }, [effectiveDocId, planScope]);

  useEffect(() => {
    loadQuizHistory();
  }, [loadQuizHistory]);

  useEffect(() => {
    loadPlanHistory();
  }, [loadPlanHistory]);

  const handleOverrideChange = (nextDoc: DocumentItem | null) => {
    setOverrideDoc(nextDoc);
    if (nextDoc && !docs.some((d) => d.id === nextDoc.id)) {
      setDocs((prev) => [nextDoc, ...prev]);
    }
    setQuiz(null);
    setQuizResult(null);
    setAnswers({});
  };

  const handleGenerateQuiz = async () => {
    if (!effectiveDocId) {
      setErr("Upload and select an indexed PDF first.");
      return;
    }
    setQuizBusy(true);
    setQuizResult(null);
    setAnswers({});
    setErr("");
    try {
      const q = await apiFetch<typeof quiz>("/api/quizzes/generate", {
        method: "POST",
        body: JSON.stringify({
          document_id: effectiveDocId,
          num_questions: numQ,
          language,
        }),
      });
      setQuiz(q);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Failed to generate quiz");
    } finally {
      setQuizBusy(false);
    }
  };

  const handleSubmitQuiz = async () => {
    if (!quiz) return;
    setQuizBusy(true);
    try {
      const res = await apiFetch<typeof quizResult>(`/api/quizzes/${quiz.id}/submit`, {
        method: "POST",
        body: JSON.stringify({ answers }),
      });
      setQuizResult(res);
      await loadQuizHistory();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Submit failed");
    } finally {
      setQuizBusy(false);
    }
  };

  const handleReopenAttempt = async (attemptId: string) => {
    setErr("");
    try {
      const detail = await apiFetch<{
        attempt_id: string;
        quiz_id: string;
        title: string;
        score: number;
        total_questions: number;
        percentage: number;
        weak_topics: string[];
        feedback: QuizResultFeedback[];
      }>(`/api/quizzes/attempts/${attemptId}`);
      setQuiz({ id: detail.quiz_id, title: detail.title, questions: [] });
      setQuizResult(detail);
      setShowQuizHistory(false);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Could not load quiz result");
    }
  };

  const handleDeleteAttempt = async (e: React.MouseEvent, attemptId: string) => {
    e.stopPropagation();
    try {
      await apiFetch(`/api/quizzes/attempts/${attemptId}`, { method: "DELETE" });
      setQuizHistory((prev) => prev.filter((a) => a.id !== attemptId));
      if (quizResult?.attempt_id === attemptId) setQuizResult(null);
    } catch {
      // ignore
    }
  };

  const handleGeneratePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!effectiveDocId) return;
    setPlanBusy(true);
    setErr("");
    try {
      const res = await apiFetch<RevisionPlanData>("/api/quizzes/revision-plan", {
        method: "POST",
        body: JSON.stringify({
          document_id: effectiveDocId,
          exam_date: examDate,
          hours_per_day: hoursPerDay,
          language,
        }),
      });
      setActivePlan(res);
      await loadPlanHistory();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Could not generate revision plan");
    } finally {
      setPlanBusy(false);
    }
  };

  const handleDeletePlan = async (e: React.MouseEvent, planId: string) => {
    e.stopPropagation();
    try {
      await apiFetch(`/api/quizzes/revision-plans/${planId}`, { method: "DELETE" });
      setPlanHistory((prev) => prev.filter((p) => p.id !== planId));
      if (activePlan?.id === planId) setActivePlan(null);
    } catch {
      // ignore
    }
  };

  const toggleTask = async (itemId: string) => {
    if (!activePlan) return;
    const res = await apiFetch<{ completed_items: string[] }>(
      `/api/quizzes/revision-plans/${activePlan.id}/toggle`,
      {
        method: "PATCH",
        body: JSON.stringify({ item_id: itemId }),
      }
    );
    setActivePlan({ ...activePlan, completed_items: res.completed_items });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            AI Quizzes &amp; Last-Minute Revision Planner
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Practice MCQs from your uploaded PDF, detect weak topics, and build an exam-date
            schedule.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedDocId}
            onChange={(e) => setSelectedDocId(e.target.value)}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-sm"
          >
            <option value="">Select Subject PDF...</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
          </select>
          <PlusPdfPicker
            defaultDocTitle={docs.find((d) => d.id === selectedDocId)?.title}
            selectedOverride={overrideDoc}
            onSelectOverride={handleOverrideChange}
            placement="bottom"
          />
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-sm"
          >
            <option value="auto">Auto Language</option>
            <option value="English">English</option>
            <option value="Tanglish">Tanglish</option>
            <option value="Tamil">Tamil</option>
            <option value="Hindi">Hindi</option>
          </select>
        </div>
      </div>

      {err && (
        <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
          {err}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        {/* AI Quiz Section */}
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <Target className="w-4 h-4 text-emerald-600" />
              AI Practice Quiz
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowQuizHistory((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold ${
                  showQuizHistory
                    ? "bg-emerald-50 border-emerald-300 text-emerald-800"
                    : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                }`}
              >
                <History className="w-3.5 h-3.5 text-emerald-600" />
                History ({quizHistory.length})
              </button>
              <select
                value={numQ}
                onChange={(e) => setNumQ(Number(e.target.value))}
                className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs"
              >
                <option value={5}>5 Questions</option>
                <option value={10}>10 Questions</option>
                <option value={15}>15 Questions</option>
              </select>
              <button
                onClick={handleGenerateQuiz}
                disabled={quizBusy || !effectiveDocId}
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
              >
                {quizBusy ? "Generating..." : "New Quiz"}
              </button>
            </div>
          </div>

          {showQuizHistory && (
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2 max-h-60 overflow-y-auto">
              <div className="flex items-center justify-between px-1">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  Completed Quiz Attempts
                </span>
                <div className="flex items-center gap-1 text-[11px]">
                  <button
                    type="button"
                    onClick={() => setQuizScope("doc")}
                    className={`px-2 py-0.5 rounded font-semibold ${
                      quizScope === "doc" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    This PDF
                  </button>
                  <button
                    type="button"
                    onClick={() => setQuizScope("all")}
                    className={`px-2 py-0.5 rounded font-semibold ${
                      quizScope === "all" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    All PDFs
                  </button>
                </div>
              </div>
              {quizHistory.length === 0 ? (
                <div className="py-3 text-center text-xs text-slate-500">
                  No completed quizzes yet. Submit a quiz to save your score and weak topics.
                </div>
              ) : (
                <div className="space-y-1.5">
                  {quizHistory.map((a) => (
                    <div
                      key={a.id}
                      onClick={() => handleReopenAttempt(a.id)}
                      className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg bg-white border border-slate-200 hover:border-emerald-300 cursor-pointer text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold text-slate-800 truncate">
                          {decodeHtmlEntities(a.quiz_title)} — {a.score}/{a.total_questions} ({a.percentage}%)
                        </div>
                        <div className="text-[10px] text-slate-500 flex items-center gap-1.5 mt-0.5">
                          <Clock className="w-3 h-3 shrink-0" />
                          <span>{formatRelativeDate(a.created_at)}</span>
                          {a.document_title && <span className="truncate">• {a.document_title}</span>}
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            downloadAuthenticatedPdf(
                              `/api/quizzes/attempts/${a.id}/pdf`,
                              `${a.document_title || "Quiz"}_${a.quiz_title}`
                            ).catch((ex) =>
                              setErr(ex instanceof Error ? ex.message : "Download failed")
                            );
                          }}
                          title="Download Quiz Result PDF"
                          className="p-1 rounded text-slate-400 hover:text-emerald-700 hover:bg-emerald-50"
                        >
                          <Download className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => handleDeleteAttempt(e, a.id)}
                          title="Delete quiz attempt"
                          className="p-1 rounded text-slate-400 hover:text-red-600 hover:bg-red-50"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {quiz && !quizResult && (
            <div className="space-y-5">
              {quiz.questions.map((q) => (
                <div key={q.index} className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2.5">
                  <div className="text-sm font-semibold text-slate-900">
                    {q.index + 1}. {decodeHtmlEntities(q.question)}
                  </div>
                  <div className="space-y-1.5">
                    {q.options.map((opt, optIdx) => (
                      <label
                        key={optIdx}
                        className={`flex items-center gap-2.5 p-2.5 rounded-lg border text-xs cursor-pointer ${
                          answers[String(q.index)] === optIdx
                            ? "bg-emerald-50 border-emerald-500 text-emerald-900 font-semibold"
                            : "bg-white border-slate-200 text-slate-700"
                        }`}
                      >
                        <input
                          type="radio"
                          name={`q-${q.index}`}
                          checked={answers[String(q.index)] === optIdx}
                          onChange={() =>
                            setAnswers((prev) => ({ ...prev, [String(q.index)]: optIdx }))
                          }
                        />
                        {decodeHtmlEntities(opt)}
                      </label>
                    ))}
                  </div>
                </div>
              ))}
              <button
                onClick={handleSubmitQuiz}
                disabled={quizBusy}
                className="w-full py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
              >
                Submit Quiz &amp; View Score
              </button>
            </div>
          )}

          {quizResult && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <Trophy className="w-6 h-6 text-emerald-600" />
                  <div>
                    <div className="font-bold text-emerald-950">
                      Score: {quizResult.score} / {quizResult.total_questions} (
                      {quizResult.percentage}%)
                    </div>
                    {quizResult.weak_topics.length > 0 && (
                      <div className="text-xs text-amber-800 mt-0.5">
                        Weak topics flagged: {quizResult.weak_topics.map(decodeHtmlEntities).join(", ")}
                      </div>
                    )}
                  </div>
                </div>
                {quizResult.attempt_id && (
                  <button
                    type="button"
                    onClick={() =>
                      downloadAuthenticatedPdf(
                        `/api/quizzes/attempts/${quizResult.attempt_id}/pdf`,
                        `${effectiveDocTitle}_Quiz_Result`
                      ).catch((ex) =>
                        setErr(ex instanceof Error ? ex.message : "Download failed")
                      )
                    }
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-300 bg-white text-emerald-800 text-xs font-semibold hover:bg-emerald-100 shrink-0"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Download PDF
                  </button>
                )}
              </div>

              {quizResult.feedback.map((f) => (
                <div
                  key={f.index}
                  className={`p-3.5 rounded-xl border text-xs space-y-1 ${
                    f.is_correct
                      ? "bg-emerald-50/40 border-emerald-200"
                      : "bg-red-50/50 border-red-200"
                  }`}
                >
                  <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                    {f.is_correct ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    ) : (
                      <XCircle className="w-4 h-4 text-red-600 shrink-0" />
                    )}
                    {decodeHtmlEntities(f.question)}
                  </div>
                  <div className="text-slate-600">{decodeHtmlEntities(f.explanation)}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Last-Minute Revision Planner */}
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <Calendar className="w-4 h-4 text-emerald-600" />
              Last-Minute Exam Revision Mode
            </h2>
            <button
              type="button"
              onClick={() => setShowPlanHistory((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold ${
                showPlanHistory
                  ? "bg-emerald-50 border-emerald-300 text-emerald-800"
                  : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              }`}
            >
              <History className="w-3.5 h-3.5 text-emerald-600" />
              Plan History ({planHistory.length})
            </button>
          </div>

          {showPlanHistory && (
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2 max-h-56 overflow-y-auto">
              <div className="flex items-center justify-between px-1">
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  Saved Revision Plans
                </span>
                <div className="flex items-center gap-1 text-[11px]">
                  <button
                    type="button"
                    onClick={() => setPlanScope("doc")}
                    className={`px-2 py-0.5 rounded font-semibold ${
                      planScope === "doc" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    This PDF
                  </button>
                  <button
                    type="button"
                    onClick={() => setPlanScope("all")}
                    className={`px-2 py-0.5 rounded font-semibold ${
                      planScope === "all" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    All PDFs
                  </button>
                </div>
              </div>
              {planHistory.length === 0 ? (
                <div className="py-3 text-center text-xs text-slate-500">
                  No revision plans generated yet.
                </div>
              ) : (
                <div className="space-y-1.5">
                  {planHistory.map((p) => (
                    <div
                      key={p.id}
                      onClick={() => {
                        setActivePlan(p);
                        setShowPlanHistory(false);
                      }}
                      className={`flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg border cursor-pointer text-xs ${
                        activePlan?.id === p.id
                          ? "bg-emerald-50 border-emerald-300"
                          : "bg-white border-slate-200 hover:border-emerald-300"
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold text-slate-800 truncate">
                          Exam Plan • {decodeHtmlEntities(p.exam_date)}
                        </div>
                        <div className="text-[10px] text-slate-500 truncate mt-0.5">
                          {p.created_at ? `${formatRelativeDate(p.created_at)} • ` : ""}
                          {decodeHtmlEntities(p.plan.strategy_summary || "")}
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            downloadAuthenticatedPdf(
                              `/api/quizzes/revision-plans/${p.id}/pdf`,
                              `${effectiveDocTitle}_Revision_Plan_${p.exam_date}`
                            ).catch((ex) =>
                              setErr(ex instanceof Error ? ex.message : "Download failed")
                            );
                          }}
                          title="Download Revision Plan PDF"
                          className="p-1 rounded text-slate-400 hover:text-emerald-700 hover:bg-emerald-50"
                        >
                          <Download className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => handleDeletePlan(e, p.id)}
                          title="Delete revision plan"
                          className="p-1 rounded text-slate-400 hover:text-red-600 hover:bg-red-50"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <form onSubmit={handleGeneratePlan} className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                Exam Date
              </label>
              <input
                type="date"
                required
                value={examDate}
                onChange={(e) => setExamDate(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                Hours / Day
              </label>
              <input
                type="number"
                min={1}
                max={16}
                value={hoursPerDay}
                onChange={(e) => setHoursPerDay(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <div className="flex items-end">
              <button
                type="submit"
                disabled={planBusy || !effectiveDocId}
                className="w-full py-2.5 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50 inline-flex items-center justify-center gap-1.5"
              >
                {planBusy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Build Plan
              </button>
            </div>
          </form>

          {activePlan && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-950 flex items-start justify-between gap-2">
                <div>
                  <div className="font-bold">Strategy ({decodeHtmlEntities(activePlan.exam_date)}):</div>
                  <div className="mt-1">{decodeHtmlEntities(activePlan.plan.strategy_summary)}</div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    downloadAuthenticatedPdf(
                      `/api/quizzes/revision-plans/${activePlan.id}/pdf`,
                      `${effectiveDocTitle}_Revision_Plan_${activePlan.exam_date}`
                    ).catch((ex) =>
                      setErr(ex instanceof Error ? ex.message : "Download failed")
                    )
                  }
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-emerald-300 bg-white text-emerald-800 text-xs font-semibold hover:bg-emerald-100 shrink-0"
                  title="Download Revision Plan as PDF"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download PDF
                </button>
              </div>

              <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
                {activePlan.plan.days?.map((day) => (
                  <div key={day.day_number} className="border border-slate-200 rounded-xl p-3.5 space-y-2">
                    <div className="text-xs font-bold text-slate-900">
                      {decodeHtmlEntities(day.date_label)}: {decodeHtmlEntities(day.focus)}
                    </div>
                    <div className="space-y-1.5">
                      {day.tasks.map((task) => {
                        const done = activePlan.completed_items.includes(task.id);
                        return (
                          <button
                            key={task.id}
                            type="button"
                            onClick={() => toggleTask(task.id)}
                            className={`w-full flex items-center gap-2.5 p-2 rounded-lg text-left text-xs transition-colors ${
                              done
                                ? "bg-emerald-50 text-emerald-800 line-through"
                                : "bg-slate-50 hover:bg-slate-100 text-slate-800"
                            }`}
                          >
                            {done ? (
                              <CheckSquare className="w-4 h-4 text-emerald-600 shrink-0" />
                            ) : (
                              <Square className="w-4 h-4 text-slate-400 shrink-0" />
                            )}
                            <span className="flex-1 font-medium">{decodeHtmlEntities(task.title)}</span>
                            <span className="text-[10px] text-slate-500">
                              {task.duration_mins} min • p.{decodeHtmlEntities(String(task.pages))}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
