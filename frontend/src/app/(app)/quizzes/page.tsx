"use client";

import React, { useEffect, useState } from "react";
import {
  Calendar,
  CheckCircle2,
  CheckSquare,
  Loader2,
  Square,
  Target,
  Trophy,
  XCircle,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { DocumentItem } from "@/lib/types";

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

interface RevisionPlanData {
  id: string;
  exam_date: string;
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
    score: number;
    total_questions: number;
    percentage: number;
    weak_topics: string[];
    feedback: QuizResultFeedback[];
  } | null>(null);
  const [quizBusy, setQuizBusy] = useState(false);

  // Revision Planner
  const [examDate, setExamDate] = useState(() => {
    const d = new Date(Date.now() + 5 * 86400000);
    return d.toISOString().slice(0, 10);
  });
  const [hoursPerDay, setHoursPerDay] = useState(4);
  const [activePlan, setActivePlan] = useState<RevisionPlanData | null>(null);
  const [planBusy, setPlanBusy] = useState(false);
  const [err, setErr] = useState("");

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

  useEffect(() => {
    if (!selectedDocId) return;
    apiFetch<RevisionPlanData[]>(`/api/quizzes/revision-plans/${selectedDocId}`)
      .then((plans) => {
        if (plans[0]) setActivePlan(plans[0]);
        else setActivePlan(null);
      })
      .catch(() => {});
  }, [selectedDocId]);

  const handleGenerateQuiz = async () => {
    if (!selectedDocId) {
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
          document_id: selectedDocId,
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
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Submit failed");
    } finally {
      setQuizBusy(false);
    }
  };

  const handleGeneratePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDocId) return;
    setPlanBusy(true);
    setErr("");
    try {
      const res = await apiFetch<RevisionPlanData>("/api/quizzes/revision-plan", {
        method: "POST",
        body: JSON.stringify({
          document_id: selectedDocId,
          exam_date: examDate,
          hours_per_day: hoursPerDay,
          language,
        }),
      });
      setActivePlan(res);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Could not generate revision plan");
    } finally {
      setPlanBusy(false);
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
        <div className="flex items-center gap-2">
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
            <div className="flex items-center gap-2">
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
                disabled={quizBusy || !selectedDocId}
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
              >
                {quizBusy ? "Generating..." : "New Quiz"}
              </button>
            </div>
          </div>

          {quiz && !quizResult && (
            <div className="space-y-5">
              {quiz.questions.map((q) => (
                <div key={q.index} className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2.5">
                  <div className="text-sm font-semibold text-slate-900">
                    {q.index + 1}. {q.question}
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
                        {opt}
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
              <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <Trophy className="w-6 h-6 text-emerald-600" />
                  <div>
                    <div className="font-bold text-emerald-950">
                      Score: {quizResult.score} / {quizResult.total_questions} (
                      {quizResult.percentage}%)
                    </div>
                    {quizResult.weak_topics.length > 0 && (
                      <div className="text-xs text-amber-800 mt-0.5">
                        Weak topics flagged: {quizResult.weak_topics.join(", ")}
                      </div>
                    )}
                  </div>
                </div>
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
                    {f.question}
                  </div>
                  <div className="text-slate-600">{f.explanation}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Last-Minute Revision Planner */}
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <Calendar className="w-4 h-4 text-emerald-600" />
            Last-Minute Exam Revision Mode
          </h2>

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
                disabled={planBusy || !selectedDocId}
                className="w-full py-2.5 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50 inline-flex items-center justify-center gap-1.5"
              >
                {planBusy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Build Plan
              </button>
            </div>
          </form>

          {activePlan && (
            <div className="space-y-4">
              <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-950">
                <div className="font-bold">Strategy ({activePlan.exam_date}):</div>
                <div className="mt-1">{activePlan.plan.strategy_summary}</div>
              </div>

              <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
                {activePlan.plan.days?.map((day) => (
                  <div key={day.day_number} className="border border-slate-200 rounded-xl p-3.5 space-y-2">
                    <div className="text-xs font-bold text-slate-900">
                      {day.date_label}: {day.focus}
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
                            <span className="flex-1 font-medium">{task.title}</span>
                            <span className="text-[10px] text-slate-500">
                              {task.duration_mins}m • p.{task.pages}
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
