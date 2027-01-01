"use client";

import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  ClipboardCheck,
  Download,
  ExternalLink,
  FileSearch,
  GraduationCap,
  HelpCircle,
  Loader2,
  ShieldCheck,
  Sparkles,
  AlertCircle,
} from "lucide-react";
import { apiFetch, downloadAuthenticatedPdf } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { DocumentItem, LearningHistoryDetail } from "@/lib/types";
import MarkdownRenderer from "@/components/MarkdownRenderer";
import HistoryDrawer from "@/components/HistoryDrawer";
import DownloadPdfButton from "@/components/DownloadPdfButton";
import PlusPdfPicker from "@/components/PlusPdfPicker";

type ExamTab = "marks" | "pyq" | "important" | "evaluator";

export default function ExamPrepPage() {
  const { user } = useAuth();
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState("");
  const [overrideDoc, setOverrideDoc] = useState<DocumentItem | null>(null);
  const [tab, setTab] = useState<ExamTab>("marks");
  const [language, setLanguage] = useState("auto");
  const [historyRefresh, setHistoryRefresh] = useState(0);

  // Dynamic Marks
  const [question, setQuestion] = useState("");
  const [marks, setMarks] = useState(16);
  const [style, setStyle] = useState("exam_oriented");
  const [marksResult, setMarksResult] = useState("");
  const [marksHistoryId, setMarksHistoryId] = useState<string | null>(null);
  const [marksBusy, setMarksBusy] = useState(false);

  // PYQ Finder
  const [pyqSubject, setPyqSubject] = useState("");
  const [pyqSubjectCode, setPyqSubjectCode] = useState("");
  const [pyqUni, setPyqUni] = useState("");
  const [pyqCollege, setPyqCollege] = useState("");
  const [pyqDept, setPyqDept] = useState("");
  const [pyqReg, setPyqReg] = useState("");
  const [pyqSem, setPyqSem] = useState("");
  const [pyqYear, setPyqYear] = useState("");
  const [pyqResult, setPyqResult] = useState<{
    verified: boolean;
    message: string;
    papers: {
      title: string;
      university?: string;
      subject?: string;
      year: string;
      regulation?: string;
      url: string;
      source_type?: "official" | "third_party" | string;
      is_pdf?: boolean;
      questions?: string[];
    }[];
    pattern_analysis?: {
      repeated_topics?: string[];
      observed_mark_pattern?: string;
      unit_trends?: string;
    } | null;
    suggested_search_links?: { label: string; url: string }[];
  } | null>(null);
  const [pyqBusy, setPyqBusy] = useState(false);

  // Important Questions & Quick Revision
  const [sheetMode, setSheetMode] = useState<"important-questions" | "quick-revision">(
    "important-questions"
  );
  const [sheetResult, setSheetResult] = useState("");
  const [sheetHistoryId, setSheetHistoryId] = useState<string | null>(null);
  const [sheetBusy, setSheetBusy] = useState(false);

  // Answer Evaluator
  const [evalTopic, setEvalTopic] = useState("");
  const [evalQ, setEvalQ] = useState("");
  const [evalMarks, setEvalMarks] = useState(10);
  const [evalAnswer, setEvalAnswer] = useState("");
  const [evalResult, setEvalResult] = useState<{
    score_awarded: number;
    feedback: {
      max_marks: number;
      verdict: string;
      strengths: string[];
      missing_concepts: string[];
      missed_keywords: string[];
      mistakes: string[];
      improvement_tips: string[];
      improved_model_answer: string;
    };
  } | null>(null);
  const [evalBusy, setEvalBusy] = useState(false);
  const [err, setErr] = useState("");

  const effectiveDocId = overrideDoc?.id || selectedDocId;
  const activeDoc =
    overrideDoc || docs.find((d) => d.id === selectedDocId) || null;
  const effectiveSubject = activeDoc?.subject_name || activeDoc?.title || "General Subject";

  useEffect(() => {
    apiFetch<DocumentItem[]>("/api/documents")
      .then((list) => {
        const ready = list.filter((d) => d.status === "ready");
        setDocs(ready);
        if (ready[0]) {
          setSelectedDocId(ready[0].id);
          setPyqSubject(ready[0].subject_name || ready[0].title);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (user?.profile) {
      setPyqUni(user.profile.university || "");
      setPyqCollege(user.profile.college || "");
      setPyqDept(user.profile.department || "");
      setPyqReg(user.profile.regulation || "");
      setPyqSem(user.profile.semester || "");
    }
  }, [user]);

  const handleOverrideChange = (nextDoc: DocumentItem | null) => {
    setOverrideDoc(nextDoc);
    if (nextDoc && !docs.some((d) => d.id === nextDoc.id)) {
      setDocs((prev) => [nextDoc, ...prev]);
    }
  };

  const handleGenerateMarks = async (e: React.FormEvent) => {
    e.preventDefault();
    setMarksBusy(true);
    setErr("");
    setMarksHistoryId(null);
    try {
      const res = await apiFetch<{ content: string }>("/api/exam/dynamic-answer", {
        method: "POST",
        body: JSON.stringify({
          document_id: effectiveDocId || null,
          question,
          marks,
          language,
          style,
        }),
      });
      setMarksResult(res.content);
      setHistoryRefresh((n) => n + 1);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Generation failed");
    } finally {
      setMarksBusy(false);
    }
  };

  const handlePyqSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    setPyqBusy(true);
    setErr("");
    try {
      const res = await apiFetch<typeof pyqResult>("/api/exam/pyq-search", {
        method: "POST",
        body: JSON.stringify({
          subject: pyqSubject,
          subject_code: pyqSubjectCode,
          university: pyqUni,
          college: pyqCollege,
          department: pyqDept,
          regulation: pyqReg,
          semester: pyqSem,
          exam_year: pyqYear,
          document_id: effectiveDocId || null,
        }),
      });
      setPyqResult(res);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "PYQ search failed");
    } finally {
      setPyqBusy(false);
    }
  };

  const handleGenerateSheet = async (mode: "important-questions" | "quick-revision") => {
    if (!effectiveDocId) {
      setErr("Please upload and select an indexed PDF first.");
      return;
    }
    setSheetMode(mode);
    setSheetBusy(true);
    setErr("");
    setSheetHistoryId(null);
    try {
      const res = await apiFetch<{ content: string }>(`/api/exam/${mode}`, {
        method: "POST",
        body: JSON.stringify({ document_id: effectiveDocId, language }),
      });
      setSheetResult(res.content);
      setHistoryRefresh((n) => n + 1);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Failed to generate sheet");
    } finally {
      setSheetBusy(false);
    }
  };

  const handleEvaluate = async (e: React.FormEvent) => {
    e.preventDefault();
    setEvalBusy(true);
    setErr("");
    try {
      const res = await apiFetch<typeof evalResult>("/api/exam/evaluate-answer", {
        method: "POST",
        body: JSON.stringify({
          document_id: effectiveDocId || null,
          topic_name: evalTopic,
          question: evalQ,
          marks_allocated: evalMarks,
          student_answer: evalAnswer,
          language,
        }),
      });
      setEvalResult(res);
      setHistoryRefresh((n) => n + 1);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Evaluation failed");
    } finally {
      setEvalBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Semester Exam Preparation Hub</h1>
          <p className="text-sm text-slate-500 mt-1">
            Custom-marks answers, genuine PYQ lookup, important questions, and AI answer grading.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedDocId}
            onChange={(e) => {
              setSelectedDocId(e.target.value);
              const found = docs.find((d) => d.id === e.target.value);
              if (found && !pyqSubject) setPyqSubject(found.subject_name || found.title);
            }}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-sm"
          >
            <option value="">General Subject (No PDF)</option>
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
            <option value="Malayalam">Malayalam</option>
            <option value="Telugu">Telugu</option>
          </select>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: "marks", label: "Dynamic Marks Answers", icon: GraduationCap },
          { id: "pyq", label: "Genuine PYQ & Patterns", icon: FileSearch },
          { id: "important", label: "Important Qs & Revision", icon: HelpCircle },
          { id: "evaluator", label: "AI Answer Evaluator", icon: ClipboardCheck },
        ].map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              onClick={() => setTab(t.id as ExamTab)}
              className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold border transition-colors ${
                active
                  ? "bg-emerald-600 border-emerald-600 text-white shadow-sm"
                  : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Icon className="w-4 h-4" />
              {t.label}
            </button>
          );
        })}
      </div>

      {err && (
        <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
          {err}
        </div>
      )}

      {tab === "marks" && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <HistoryDrawer
            featureType="marks_answer"
            activeDocId={effectiveDocId || null}
            refreshTrigger={historyRefresh}
            label="Marks Answer History"
            onSelect={(item: LearningHistoryDetail) => {
              setQuestion(item.question || "");
              setMarksResult(item.answer_markdown);
              setMarksHistoryId(item.id);
              const metaMarks = Number((item.metadata || {}).marks);
              if (!Number.isNaN(metaMarks) && metaMarks > 0) setMarks(metaMarks);
            }}
          />
          <form onSubmit={handleGenerateMarks} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Exam Question
              </label>
              <input
                required
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="e.g. Explain Database Architecture and Data Independence in detail."
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
              />
            </div>

            <div className="flex flex-wrap items-center gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Marks (Enter any number 1–100)
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={marks}
                    onChange={(e) => setMarks(Number(e.target.value))}
                    className="w-24 px-3 py-2 rounded-xl border border-slate-200 text-sm font-bold text-emerald-800"
                  />
                  {[2, 5, 6, 10, 13, 16].map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setMarks(m)}
                      className={`px-2.5 py-1.5 rounded-lg text-xs font-semibold ${
                        marks === m
                          ? "bg-emerald-600 text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                      }`}
                    >
                      {m}M
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Style</label>
                <select
                  value={style}
                  onChange={(e) => setStyle(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm bg-white"
                >
                  <option value="exam_oriented">University Exam Oriented</option>
                  <option value="simple">Simple Easy-to-Understand</option>
                  <option value="detailed">Deep Detailed</option>
                  <option value="comparison">Comparison &amp; Table Focus</option>
                </select>
              </div>
            </div>

            <button
              type="submit"
              disabled={marksBusy}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 disabled:opacity-50"
            >
              {marksBusy ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Sparkles className="w-4 h-4" />
              )}
              Generate {marks}-Mark Answer
            </button>
          </form>

          {marksResult && (
            <div className="pt-4 border-t border-slate-100">
              <MarkdownRenderer content={marksResult} />
              <DownloadPdfButton
                title={`${marks}-Mark Answer: ${question || effectiveSubject}`}
                featureType="marks_answer"
                subjectName={effectiveSubject}
                topicName={question}
                question={question}
                answerMarkdown={marksResult}
                historyId={marksHistoryId}
                metadata={{ marks }}
              />
            </div>
          )}
        </div>
      )}

      {tab === "pyq" && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <form onSubmit={handlePyqSearch} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <input
              required
              value={pyqSubject}
              onChange={(e) => setPyqSubject(e.target.value)}
              placeholder="Subject Name (e.g. Cloud Computing)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqSubjectCode}
              onChange={(e) => setPyqSubjectCode(e.target.value)}
              placeholder="Subject Code (e.g. CCS335)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqUni}
              onChange={(e) => setPyqUni(e.target.value)}
              placeholder="University (e.g. Anna University)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqCollege}
              onChange={(e) => setPyqCollege(e.target.value)}
              placeholder="College / Autonomous (optional)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqDept}
              onChange={(e) => setPyqDept(e.target.value)}
              placeholder="Department (e.g. CSE)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqReg}
              onChange={(e) => setPyqReg(e.target.value)}
              placeholder="Regulation (e.g. R2021)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqSem}
              onChange={(e) => setPyqSem(e.target.value)}
              placeholder="Semester (e.g. 5)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <input
              value={pyqYear}
              onChange={(e) => setPyqYear(e.target.value)}
              placeholder="Exam Year (e.g. 2024)"
              className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
            />
            <button
              type="submit"
              disabled={pyqBusy}
              className="sm:col-span-2 lg:col-span-4 inline-flex items-center justify-center gap-2 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
            >
              {pyqBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileSearch className="w-4 h-4" />}
              Search Genuine Previous-Year Papers
            </button>
          </form>

          {pyqResult && (
            <div className="space-y-4 pt-2">
              <div
                className={`p-4 rounded-xl border text-sm flex items-start gap-2.5 ${
                  pyqResult.verified
                    ? "bg-emerald-50 border-emerald-200 text-emerald-950"
                    : "bg-amber-50 border-amber-200 text-amber-950"
                }`}
              >
                {pyqResult.verified ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
                ) : (
                  <AlertCircle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                )}
                <div className="space-y-2">
                  <div className="font-semibold">{pyqResult.message}</div>
                  {pyqResult.suggested_search_links && pyqResult.suggested_search_links.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {pyqResult.suggested_search_links.map((l) => (
                        <a
                          key={l.url}
                          href={l.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/80 border border-slate-200 text-xs font-semibold text-emerald-800 hover:bg-white"
                        >
                          {l.label} <ExternalLink className="w-3 h-3" />
                        </a>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {pyqResult.papers.map((p, idx) => (
                <div key={idx} className="p-4 rounded-xl border border-slate-200 space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="font-bold text-slate-900">{p.title}</div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        {[p.university, p.subject, p.regulation].filter(Boolean).join(" • ")}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                          p.source_type === "official_university"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        <ShieldCheck className="w-3 h-3" />
                        {p.source_type === "official_university"
                          ? "Official University"
                          : "Third-Party Archive"}
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold">
                        {p.year}
                      </span>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <a
                      href={p.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-xs text-emerald-700 font-semibold hover:underline"
                    >
                      {p.is_pdf ? "View PDF Source" : "Open Source Page"} <ExternalLink className="w-3 h-3" />
                    </a>
                    {p.is_pdf && (
                      <button
                        type="button"
                        onClick={() =>
                          downloadAuthenticatedPdf(
                            `/api/exam/pyq-download?url=${encodeURIComponent(p.url)}`,
                            p.title || "previous_year_paper"
                          ).catch((e) =>
                            setErr(e instanceof Error ? e.message : "Could not download remote PDF")
                          )
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 border border-emerald-200 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
                      >
                        <Download className="w-3 h-3" />
                        Download PDF
                      </button>
                    )}
                  </div>
                </div>
              ))}

              {pyqResult.pattern_analysis && (
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2 text-sm">
                  <div className="font-bold text-slate-900">Observed Exam Pattern Analysis</div>
                  <p className="text-xs text-slate-600">
                    {pyqResult.pattern_analysis.observed_mark_pattern}
                  </p>
                  <p className="text-xs text-slate-600">
                    {pyqResult.pattern_analysis.unit_trends}
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "important" && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <div className="flex flex-wrap gap-2">
            <HistoryDrawer
              featureType="important_questions"
              activeDocId={effectiveDocId || null}
              refreshTrigger={historyRefresh}
              label="Important Qs History"
              onSelect={(item: LearningHistoryDetail) => {
                setSheetMode("important-questions");
                setSheetResult(item.answer_markdown);
                setSheetHistoryId(item.id);
              }}
            />
            <HistoryDrawer
              featureType="quick_revision"
              activeDocId={effectiveDocId || null}
              refreshTrigger={historyRefresh}
              label="Revision Sheet History"
              onSelect={(item: LearningHistoryDetail) => {
                setSheetMode("quick-revision");
                setSheetResult(item.answer_markdown);
                setSheetHistoryId(item.id);
              }}
            />
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              onClick={() => handleGenerateSheet("important-questions")}
              disabled={sheetBusy}
              className={`px-4 py-2.5 rounded-xl text-sm font-semibold ${
                sheetMode === "important-questions"
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-100 text-slate-700"
              }`}
            >
              Generate Important Questions (2M / 6M / 16M)
            </button>
            <button
              onClick={() => handleGenerateSheet("quick-revision")}
              disabled={sheetBusy}
              className={`px-4 py-2.5 rounded-xl text-sm font-semibold ${
                sheetMode === "quick-revision"
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-100 text-slate-700"
              }`}
            >
              Generate Quick Revision Cheat Sheet
            </button>
          </div>
          {sheetBusy ? (
            <Loader2 className="w-6 h-6 animate-spin text-emerald-600 mx-auto my-10" />
          ) : (
            sheetResult && (
              <div>
                <MarkdownRenderer content={sheetResult} />
                <DownloadPdfButton
                  title={
                    sheetMode === "important-questions"
                      ? `Important Questions - ${effectiveSubject}`
                      : `Quick Revision Cheat Sheet - ${effectiveSubject}`
                  }
                  featureType={
                    sheetMode === "important-questions" ? "important_questions" : "quick_revision"
                  }
                  subjectName={effectiveSubject}
                  topicName={
                    sheetMode === "important-questions"
                      ? "Important Questions"
                      : "Quick Revision"
                  }
                  answerMarkdown={sheetResult}
                  historyId={sheetHistoryId}
                />
              </div>
            )
          )}
        </div>
      )}

      {tab === "evaluator" && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-5">
          <form onSubmit={handleEvaluate} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input
                value={evalTopic}
                onChange={(e) => setEvalTopic(e.target.value)}
                placeholder="Topic Name (e.g. Normalization)"
                className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
              />
              <input
                required
                value={evalQ}
                onChange={(e) => setEvalQ(e.target.value)}
                placeholder="Exam Question"
                className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
              />
              <input
                type="number"
                min={1}
                max={100}
                value={evalMarks}
                onChange={(e) => setEvalMarks(Number(e.target.value))}
                placeholder="Max Marks"
                className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <textarea
              required
              rows={6}
              value={evalAnswer}
              onChange={(e) => setEvalAnswer(e.target.value)}
              placeholder="Write or paste your practice answer here for AI evaluation..."
              className="w-full px-3.5 py-3 rounded-xl border border-slate-200 text-sm"
            />
            <button
              type="submit"
              disabled={evalBusy}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
            >
              {evalBusy ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <ClipboardCheck className="w-4 h-4" />
              )}
              Evaluate My Answer
            </button>
          </form>

          {evalResult && (
            <div className="pt-4 border-t border-slate-100 space-y-4">
              <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between">
                <div>
                  <div className="text-xs font-bold uppercase text-emerald-700">Estimated Score</div>
                  <div className="text-2xl font-extrabold text-emerald-950">
                    {evalResult.score_awarded} / {evalResult.feedback.max_marks}
                  </div>
                </div>
                <div className="text-sm font-medium text-emerald-900 max-w-md text-right">
                  {evalResult.feedback.verdict}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
                <div className="p-4 rounded-xl border border-slate-200">
                  <div className="font-bold text-slate-900 mb-2">Missing Concepts</div>
                  <ul className="list-disc ml-5 space-y-1 text-xs text-slate-700">
                    {evalResult.feedback.missing_concepts.map((c, i) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>
                <div className="p-4 rounded-xl border border-slate-200">
                  <div className="font-bold text-slate-900 mb-2">Missed Keywords</div>
                  <div className="flex flex-wrap gap-1.5">
                    {evalResult.feedback.missed_keywords.map((kw, i) => (
                      <span
                        key={i}
                        className="px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 text-xs font-semibold"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                <div className="font-bold text-slate-900 text-sm mb-2">Improved Model Answer</div>
                <MarkdownRenderer content={evalResult.feedback.improved_model_answer} />
              </div>

              <DownloadPdfButton
                title={`Answer Evaluation: ${evalQ || evalTopic || effectiveSubject}`}
                featureType="answer_evaluation"
                subjectName={effectiveSubject}
                topicName={evalTopic || evalQ}
                question={evalQ}
                answerMarkdown={`## Estimated Score: ${evalResult.score_awarded} / ${evalResult.feedback.max_marks}\n\n**Verdict:** ${evalResult.feedback.verdict}\n\n### Missing Concepts\n${evalResult.feedback.missing_concepts.map((c) => `- ${c}`).join("\n")}\n\n### Missed Keywords\n${evalResult.feedback.missed_keywords.join(", ")}\n\n### Improved Model Answer\n${evalResult.feedback.improved_model_answer}`}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
