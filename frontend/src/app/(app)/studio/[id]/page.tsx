"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import {
  BookOpen,
  CheckCircle2,
  Circle,
  Clock,
  Edit3,
  Eye,
  EyeOff,
  FileSearch,
  Globe2,
  GraduationCap,
  History,
  Download,
  Layers,
  Loader2,
  MessageSquare,
  PlayCircle,
  Plus,
  Send,
  Sparkles,
  Trash2,
  Youtube,
  ExternalLink,
} from "lucide-react";
import {
  apiFetch,
  decodeHtmlEntities,
  downloadAuthenticatedPdf,
  fetchPrivatePdfBlobUrl,
  streamChat,
} from "@/lib/api";
import {
  ChatMessageItem,
  ChatSessionItem,
  DocumentDetail,
  DocumentItem,
  LearningHistoryDetail,
  TopicItem,
} from "@/lib/types";
import MarkdownRenderer from "@/components/MarkdownRenderer";
import VoiceControls from "@/components/VoiceControls";
import StructureEditorModal from "@/components/StructureEditorModal";
import HistoryDrawer from "@/components/HistoryDrawer";
import DownloadPdfButton from "@/components/DownloadPdfButton";
import PlusPdfPicker from "@/components/PlusPdfPicker";

type StudioTab = "topic" | "full_pdf" | "chat" | "search_examples" | "marks";

function StudioContent() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const docId = params.id;

  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfPage, setPdfPage] = useState(1);
  const [showPdfPane, setShowPdfPane] = useState(true);
  const [showEditor, setShowEditor] = useState(false);

  const [tab, setTab] = useState<StudioTab>("topic");
  const [language, setLanguage] = useState("auto");
  const [overrideDoc, setOverrideDoc] = useState<DocumentItem | null>(null);
  const [historyRefresh, setHistoryRefresh] = useState(0);

  // Topic Deep Dive State
  const [activeTopic, setActiveTopic] = useState<TopicItem | null>(null);
  const [topicExplanation, setTopicExplanation] = useState("");
  const [topicHistoryId, setTopicHistoryId] = useState<string | null>(null);
  const [topicBusy, setTopicBusy] = useState(false);
  const [ytVideos, setYtVideos] = useState<{
    configured: boolean;
    direct_search_url: string;
    quick_search_links?: { label: string; url: string }[];
    videos: { video_id: string; title: string; channel: string; thumbnail: string; url: string }[];
    message?: string;
  } | null>(null);

  // Full PDF Summary State
  const [fullSummary, setFullSummary] = useState("");
  const [fullHistoryId, setFullHistoryId] = useState<string | null>(null);
  const [fullBusy, setFullBusy] = useState(false);

  // Chat State
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [chatStreaming, setChatStreaming] = useState(false);
  const [chatSessions, setChatSessions] = useState<ChatSessionItem[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [historyScope, setHistoryScope] = useState<"doc" | "all">("doc");
  const chatEndRef = useRef<HTMLDivElement>(null);

  // Topic Search & Real-World Examples State
  const [searchQuery, setSearchQuery] = useState("");
  const [searchAnswer, setSearchAnswer] = useState("");
  const [searchHistoryId, setSearchHistoryId] = useState<string | null>(null);
  const [searchModeLabel, setSearchModeLabel] = useState<"topic_search" | "real_world_examples">("topic_search");
  const [searchBusy, setSearchBusy] = useState(false);
  const [exampleDomain, setExampleDomain] = useState("auto");

  // Quick Marks Answer State
  const [marksQ, setMarksQ] = useState("");
  const [marksVal, setMarksVal] = useState(10);
  const [marksAnswer, setMarksAnswer] = useState("");
  const [marksHistoryId, setMarksHistoryId] = useState<string | null>(null);
  const [marksBusy, setMarksBusy] = useState(false);

  const [errorMsg, setErrorMsg] = useState("");
  const effectiveDocId = overrideDoc?.id || docId;
  const effectiveDocTitle = overrideDoc?.title || doc?.title || "Document";
  const effectiveSubject = overrideDoc?.subject_name || overrideDoc?.title || doc?.subject_name || doc?.title || "";

  const loadDocument = useCallback(async () => {
    try {
      const detail = await apiFetch<DocumentDetail>(`/api/documents/${docId}`);
      setDoc(detail);
      const allTopics = detail.units.flatMap((u) => u.topics);
      const queryTopicId = searchParams.get("topic");
      const target =
        (queryTopicId && allTopics.find((t) => t.id === queryTopicId)) ||
        allTopics.find((t) => t.progress_status !== "completed") ||
        allTopics[0] ||
        null;
      setActiveTopic((prev) => (prev ? allTopics.find((t) => t.id === prev.id) || target : target));
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to load document");
    } finally {
      setLoading(false);
    }
  }, [docId, searchParams]);

  useEffect(() => {
    loadDocument();
  }, [loadDocument]);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    fetchPrivatePdfBlobUrl(docId)
      .then((url) => {
        if (active) {
          createdUrl = url;
          setPdfBlobUrl(url);
        } else {
          URL.revokeObjectURL(url);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [docId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const loadChatSessions = useCallback(async () => {
    setSessionsLoading(true);
    try {
      const targetId = overrideDoc?.id || docId;
      const qs = historyScope === "doc" ? `?document_id=${encodeURIComponent(targetId)}` : "";
      const list = await apiFetch<ChatSessionItem[]>(`/api/chat/sessions${qs}`);
      const filtered =
        historyScope === "doc" ? list.filter((s) => s.document_id === targetId) : list;
      setChatSessions(filtered);
    } catch {
      // non-fatal
    } finally {
      setSessionsLoading(false);
    }
  }, [docId, overrideDoc?.id, historyScope]);

  const handleOverrideChange = (nextDoc: DocumentItem | null) => {
    setOverrideDoc(nextDoc);
    // Keep contexts isolated when switching the additional PDF
    setSessionId(null);
    setMessages([]);
    setFullSummary("");
    setFullHistoryId(null);
  };

  useEffect(() => {
    loadChatSessions();
  }, [loadChatSessions]);

  const handleSelectSession = async (id: string) => {
    setErrorMsg("");
    try {
      const detail = await apiFetch<{
        id: string;
        messages: ChatMessageItem[];
      }>(`/api/chat/sessions/${id}`);
      setSessionId(detail.id);
      setMessages(detail.messages || []);
      setShowHistory(false);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Could not load chat session");
    }
  };

  const handleNewChat = () => {
    setSessionId(null);
    setMessages([]);
    setShowHistory(false);
  };

  const handleDeleteSession = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    try {
      await apiFetch(`/api/chat/sessions/${id}`, { method: "DELETE" });
      setChatSessions((prev) => prev.filter((s) => s.id !== id));
      if (sessionId === id) {
        setSessionId(null);
        setMessages([]);
      }
    } catch {
      // ignore
    }
  };

  const formatChatDate = (iso: string) => {
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return "";
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const startOfDate = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate()).getTime();
    const diffDays = Math.round((startOfToday - startOfDate) / 86400000);
    const timeStr = dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    if (diffDays === 0) return `Today, ${timeStr}`;
    if (diffDays === 1) return `Yesterday, ${timeStr}`;
    return `${dt.toLocaleDateString([], { month: "short", day: "numeric" })}, ${timeStr}`;
  };

  const jumpToPage = (page: number) => {
    setPdfPage(Math.max(1, page));
    setShowPdfPane(true);
  };

  const handleExplainTopic = async (topic: TopicItem, forceRefresh = false) => {
    setActiveTopic(topic);
    setTab("topic");
    setPdfPage(topic.page_start);
    setTopicBusy(true);
    setErrorMsg("");
    setTopicHistoryId(null);
    setYtVideos(null);
    try {
      const res = await apiFetch<{ content: string; progress_status: string }>(
        `/api/learning/${docId}/explain-topic`,
        {
          method: "POST",
          body: JSON.stringify({
            topic_id: topic.id,
            language,
            include_examples: true,
            force_refresh: forceRefresh,
          }),
        }
      );
      setTopicExplanation(res.content);
      setHistoryRefresh((n) => n + 1);
      await loadDocument();

      // Load YouTube recommendations in parallel
      apiFetch<typeof ytVideos>(
        `/api/learning/youtube?subject=${encodeURIComponent(
          doc?.subject_name || doc?.title || ""
        )}&topic=${encodeURIComponent(topic.title)}`
      )
        .then(setYtVideos)
        .catch(() => {});
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Could not explain topic");
    } finally {
      setTopicBusy(false);
    }
  };

  const handleMarkTopicCompleted = async (topic: TopicItem) => {
    const nextStatus = topic.progress_status === "completed" ? "in_progress" : "completed";
    await apiFetch(`/api/learning/topics/${topic.id}/progress`, {
      method: "PATCH",
      body: JSON.stringify({ status: nextStatus }),
    });
    await loadDocument();
  };

  const handleContinueNext = async () => {
    const next = await apiFetch<{
      has_next: boolean;
      topic_id?: string;
    }>(`/api/learning/${docId}/next-topic`);
    if (next.has_next && next.topic_id && doc) {
      const found = doc.units.flatMap((u) => u.topics).find((t) => t.id === next.topic_id);
      if (found) await handleExplainTopic(found);
    }
  };

  const handleFullSummary = async (forceRefresh = false) => {
    setTab("full_pdf");
    setFullBusy(true);
    setErrorMsg("");
    setFullHistoryId(null);
    try {
      const res = await apiFetch<{ content: string }>(`/api/learning/${effectiveDocId}/full-summary`, {
        method: "POST",
        body: JSON.stringify({ language, force_refresh: forceRefresh }),
      });
      setFullSummary(res.content);
      setHistoryRefresh((n) => n + 1);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to summarize PDF");
    } finally {
      setFullBusy(false);
    }
  };

  const handleSendChat = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const q = chatInput.trim();
    if (!q || chatStreaming) return;
    setChatInput("");
    setErrorMsg("");
    setMessages((prev) => [...prev, { role: "user", content: q }, { role: "assistant", content: "" }]);
    setChatStreaming(true);

    await streamChat(
      {
        session_id: sessionId,
        document_id: effectiveDocId,
        message: q,
        language,
      },
      {
        onMeta: (meta) => {
          setSessionId(meta.session_id);
          setMessages((prev) => {
            const copy = [...prev];
            const last = copy[copy.length - 1];
            if (last?.role === "assistant") {
              copy[copy.length - 1] = {
                ...last,
                detected_language: meta.detected_language,
                intent: meta.intent,
                citations: meta.citations,
              };
            }
            return copy;
          });
        },
        onToken: (text) => {
          setMessages((prev) => {
            const copy = [...prev];
            const last = copy[copy.length - 1];
            if (last?.role === "assistant") {
              copy[copy.length - 1] = { ...last, content: last.content + text };
            }
            return copy;
          });
        },
        onDone: () => {
          loadChatSessions();
        },
        onError: (detail) => {
          setErrorMsg(detail);
        },
      }
    );
    setChatStreaming(false);
    loadChatSessions();
  };

  const handleTopicSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    setSearchBusy(true);
    setErrorMsg("");
    setSearchHistoryId(null);
    setSearchModeLabel("topic_search");
    try {
      const res = await apiFetch<{ content: string; cited_pages: number[] }>(
        `/api/learning/${effectiveDocId}/search-topic`,
        {
          method: "POST",
          body: JSON.stringify({ query: searchQuery, language }),
        }
      );
      setSearchAnswer(res.content);
      setHistoryRefresh((n) => n + 1);
      if (effectiveDocId === docId && res.cited_pages?.[0]) setPdfPage(res.cited_pages[0]);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Topic search failed");
    } finally {
      setSearchBusy(false);
    }
  };

  const handleRealWorldExamples = async () => {
    const topicText = searchQuery.trim() || activeTopic?.title;
    if (!topicText) return;
    setSearchBusy(true);
    setErrorMsg("");
    setSearchHistoryId(null);
    setSearchModeLabel("real_world_examples");
    try {
      const res = await apiFetch<{ content: string }>(
        `/api/learning/real-world-examples?document_id=${effectiveDocId}`,
        {
          method: "POST",
          body: JSON.stringify({ topic: topicText, domain: exampleDomain, language }),
        }
      );
      setSearchAnswer(res.content);
      setHistoryRefresh((n) => n + 1);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Example generation failed");
    } finally {
      setSearchBusy(false);
    }
  };

  const handleQuickMarks = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = marksQ.trim() || activeTopic?.title;
    if (!q) return;
    setMarksBusy(true);
    setErrorMsg("");
    setMarksHistoryId(null);
    try {
      const res = await apiFetch<{ content: string; cited_pages: number[] }>(
        `/api/exam/dynamic-answer`,
        {
          method: "POST",
          body: JSON.stringify({
            document_id: effectiveDocId,
            question: q,
            marks: marksVal,
            language,
            style: "exam_oriented",
          }),
        }
      );
      setMarksAnswer(res.content);
      setHistoryRefresh((n) => n + 1);
      if (effectiveDocId === docId && res.cited_pages?.[0]) setPdfPage(res.cited_pages[0]);
    } catch (e: unknown) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to generate marks answer");
    } finally {
      setMarksBusy(false);
    }
  };

  if (loading || !doc) {
    return (
      <div className="flex items-center justify-center py-24">
        <Loader2 className="w-7 h-7 animate-spin text-emerald-600" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Studio Top Bar */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-slate-900">{doc.title}</h1>
          <div className="text-xs text-slate-500">
            {doc.page_count} pages • {doc.completed_topics}/{doc.total_topics} topics completed
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 bg-slate-50 text-xs">
            <Globe2 className="w-3.5 h-3.5 text-emerald-600" />
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="bg-transparent font-medium text-slate-700 focus:outline-none"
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

          <button
            onClick={handleContinueNext}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
          >
            <PlayCircle className="w-3.5 h-3.5" />
            Continue Next Topic
          </button>

          <button
            onClick={() => setShowEditor(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Edit3 className="w-3.5 h-3.5" />
            Edit Topics
          </button>

          <button
            onClick={() => setShowPdfPane(!showPdfPane)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {showPdfPane ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
            {showPdfPane ? "Hide PDF" : "Show PDF"}
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
          {errorMsg}
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Left: Unit & Topic Tree */}
        <div className="xl:col-span-3 bg-white rounded-2xl border border-slate-200 p-3 max-h-[78vh] overflow-y-auto">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-500 px-2 pb-2">
            Units &amp; Topics
          </div>
          <div className="space-y-3">
            {doc.units.map((u) => (
              <div key={u.id} className="space-y-1">
                <div className="px-2 py-1.5 rounded-lg bg-emerald-50/70 text-xs font-bold text-emerald-900 flex items-center justify-between">
                  <span className="truncate">
                    U{u.unit_number}: {u.title}
                  </span>
                  <span className="text-[10px] text-emerald-700 shrink-0 ml-1">
                    p.{u.page_start}-{u.page_end}
                  </span>
                </div>
                {u.topics.map((t) => {
                  const isActive = activeTopic?.id === t.id;
                  const isDone = t.progress_status === "completed";
                  return (
                    <div
                      key={t.id}
                      className={`flex items-start gap-2 px-2.5 py-2 rounded-xl text-xs cursor-pointer transition-colors ${
                        isActive
                          ? "bg-emerald-600 text-white"
                          : "hover:bg-slate-50 text-slate-700"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleMarkTopicCompleted(t);
                        }}
                        className="mt-0.5 shrink-0"
                        title={isDone ? "Completed (click to toggle)" : "Mark completed"}
                      >
                        {isDone ? (
                          <CheckCircle2
                            className={`w-4 h-4 ${isActive ? "text-white" : "text-emerald-600"}`}
                          />
                        ) : (
                          <Circle
                            className={`w-4 h-4 ${isActive ? "text-emerald-200" : "text-slate-300"}`}
                          />
                        )}
                      </button>
                      <div
                        className="flex-1 min-w-0"
                        onClick={() => handleExplainTopic(t)}
                      >
                        <div className="font-semibold leading-snug">{t.title}</div>
                        <div
                          className={`text-[10px] mt-0.5 ${
                            isActive ? "text-emerald-100" : "text-slate-400"
                          }`}
                        >
                          Pages {t.page_start}–{t.page_end}
                          {t.has_diagrams ? " • Diagram" : ""}
                          {t.has_tables ? " • Table" : ""}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>

        {/* Center: Private PDF Viewer */}
        {showPdfPane && (
          <div className="xl:col-span-4 bg-white rounded-2xl border border-slate-200 overflow-hidden flex flex-col h-[78vh]">
            <div className="px-3.5 py-2.5 border-b border-slate-100 flex items-center justify-between bg-slate-50">
              <span className="text-xs font-semibold text-slate-700">
                Private PDF Viewer • Page {pdfPage} / {doc.page_count}
              </span>
              <div className="flex items-center gap-1.5">
                <input
                  type="number"
                  min={1}
                  max={doc.page_count || 1}
                  value={pdfPage}
                  onChange={(e) => setPdfPage(Math.max(1, Number(e.target.value)))}
                  className="w-14 px-2 py-1 rounded border border-slate-200 text-xs bg-white"
                />
                {pdfBlobUrl && (
                  <a
                    href={`${pdfBlobUrl}#page=${pdfPage}`}
                    target="_blank"
                    rel="noreferrer"
                    className="p-1 rounded hover:bg-slate-200 text-slate-600"
                    title="Open PDF in new tab"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
              </div>
            </div>
            {pdfBlobUrl ? (
              <iframe
                key={`${pdfBlobUrl}-${pdfPage}`}
                src={`${pdfBlobUrl}#page=${pdfPage}`}
                className="w-full flex-1 bg-slate-100"
                title={doc.title}
              />
            ) : (
              <div className="flex-1 flex items-center justify-center text-xs text-slate-400">
                Loading private PDF...
              </div>
            )}
          </div>
        )}

        {/* Right: AI Learning Tabs */}
        <div
          className={`${
            showPdfPane ? "xl:col-span-5" : "xl:col-span-9"
          } bg-white rounded-2xl border border-slate-200 flex flex-col h-[78vh]`}
        >
          {/* Tab Bar */}
          <div className="px-3 pt-2.5 border-b border-slate-100 flex flex-wrap gap-1">
            {[
              { id: "topic", label: "Topic Deep-Dive", icon: BookOpen },
              { id: "full_pdf", label: "Full PDF Summary", icon: Layers },
              { id: "chat", label: "AI Chat", icon: MessageSquare },
              { id: "search_examples", label: "Search & Examples", icon: FileSearch },
              { id: "marks", label: "Marks Answer", icon: GraduationCap },
            ].map((t) => {
              const Icon = t.icon;
              const active = tab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => {
                    setTab(t.id as StudioTab);
                    if (t.id === "full_pdf" && !fullSummary && !fullBusy) {
                      handleFullSummary(false);
                    }
                  }}
                  className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-t-xl text-xs font-semibold border-b-2 transition-colors ${
                    active
                      ? "border-emerald-600 text-emerald-800 bg-emerald-50/50"
                      : "border-transparent text-slate-500 hover:text-slate-800"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t.label}
                </button>
              );
            })}
          </div>

          {/* Tab Content */}
          <div className="flex-1 overflow-y-auto p-4">
            {tab === "topic" && (
              <div className="space-y-4">
                {activeTopic ? (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-100">
                      <div>
                        <h2 className="font-bold text-slate-900">{activeTopic.title}</h2>
                        <div className="text-xs text-slate-500">
                          Pages {activeTopic.page_start}–{activeTopic.page_end}
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <VoiceControls
                          onTranscript={(txt) => {
                            setTab("chat");
                            setChatInput(txt);
                          }}
                          textToRead={topicExplanation}
                        />
                        <button
                          onClick={() => handleExplainTopic(activeTopic, false)}
                          disabled={topicBusy}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
                        >
                          {topicBusy ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Sparkles className="w-3.5 h-3.5" />
                          )}
                          {topicExplanation ? "Re-Explain" : "Explain Topic in Detail"}
                        </button>
                        <button
                          onClick={() => handleMarkTopicCompleted(activeTopic)}
                          className={`px-3 py-1.5 rounded-xl text-xs font-semibold border ${
                            activeTopic.progress_status === "completed"
                              ? "bg-emerald-50 border-emerald-300 text-emerald-800"
                              : "border-slate-200 text-slate-700 hover:bg-slate-50"
                          }`}
                        >
                          {activeTopic.progress_status === "completed"
                            ? "Completed ✓"
                            : "Mark Complete"}
                        </button>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
                      <HistoryDrawer
                        featureType="topic_deep_dive"
                        activeDocId={docId}
                        refreshTrigger={historyRefresh}
                        label="Topic History"
                        onSelect={(item: LearningHistoryDetail) => {
                          setTopicExplanation(item.answer_markdown);
                          setTopicHistoryId(item.id);
                          const topicIdMeta = item.metadata?.topic_id;
                          const allTopics = doc.units.flatMap((u) => u.topics);
                          const found =
                            (typeof topicIdMeta === "string" &&
                              allTopics.find((t) => t.id === topicIdMeta)) ||
                            (item.topic_name &&
                              allTopics.find((t) => t.title === item.topic_name)) ||
                            null;
                          if (found) setActiveTopic(found);
                        }}
                      />
                    </div>

                    {topicBusy ? (
                      <div className="py-12 flex flex-col items-center gap-2 text-xs text-slate-500">
                        <Loader2 className="w-6 h-6 animate-spin text-emerald-600" />
                        Analyzing PDF pages, tables &amp; diagrams...
                      </div>
                    ) : topicExplanation ? (
                      <>
                        <MarkdownRenderer content={topicExplanation} onPageClick={jumpToPage} />
                        <DownloadPdfButton
                          title={`Topic Explanation: ${activeTopic.title}`}
                          featureType="topic_deep_dive"
                          subjectName={doc.subject_name || doc.title}
                          topicName={activeTopic.title}
                          answerMarkdown={topicExplanation}
                          historyId={topicHistoryId}
                        />
                      </>
                    ) : (
                      <div className="py-10 text-center text-sm text-slate-500">
                        Click <strong>Explain Topic in Detail</strong> or pick any topic on the left
                        to begin guided step-by-step learning.
                      </div>
                    )}

                    {/* YouTube Recommendations */}
                    {ytVideos && (
                      <div className="mt-6 pt-4 border-t border-slate-100 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                            <Youtube className="w-4 h-4 text-red-600" />
                            Recommended Educational Videos
                          </span>
                          <a
                            href={ytVideos.direct_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs text-emerald-700 font-semibold hover:underline inline-flex items-center gap-1"
                          >
                            Search YouTube <ExternalLink className="w-3 h-3" />
                          </a>
                        </div>
                        {ytVideos.videos.length > 0 ? (
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                            {ytVideos.videos.slice(0, 4).map((v) => (
                              <a
                                key={v.video_id}
                                href={v.url}
                                target="_blank"
                                rel="noreferrer"
                                className="p-2.5 rounded-xl border border-slate-200 hover:border-emerald-300 flex gap-2.5 items-center"
                              >
                                {v.thumbnail && (
                                  <img
                                    src={v.thumbnail}
                                    alt={decodeHtmlEntities(v.title)}
                                    className="w-16 h-11 object-cover rounded-lg shrink-0"
                                  />
                                )}
                                <div className="min-w-0">
                                  <div className="text-xs font-semibold text-slate-800 line-clamp-2">
                                    {decodeHtmlEntities(v.title)}
                                  </div>
                                  <div className="text-[10px] text-slate-500 truncate">
                                    {decodeHtmlEntities(v.channel)}
                                  </div>
                                </div>
                              </a>
                            ))}
                          </div>
                        ) : (
                          <div className="space-y-2">
                            <p className="text-xs text-slate-500">{ytVideos.message}</p>
                            {ytVideos.quick_search_links && ytVideos.quick_search_links.length > 0 && (
                              <div className="flex flex-wrap gap-2">
                                {ytVideos.quick_search_links.map((ql) => (
                                  <a
                                    key={ql.url}
                                    href={ql.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs font-medium text-emerald-700 hover:border-emerald-300 hover:bg-emerald-50"
                                  >
                                    <Youtube className="w-3.5 h-3.5 text-red-600" />
                                    {ql.label}
                                    <ExternalLink className="w-3 h-3" />
                                  </a>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                ) : (
                  <div className="py-10 text-center text-sm text-slate-500">
                    No topics mapped yet. Click Edit Topics to add one.
                  </div>
                )}
              </div>
            )}

            {tab === "full_pdf" && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
                  <div>
                    <h2 className="font-bold text-slate-900 text-sm">
                      Complete PDF Explanation (Unit-by-Unit)
                    </h2>
                    {overrideDoc && (
                      <div className="text-[11px] text-emerald-700 font-medium">
                        Using additional PDF: {overrideDoc.title}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <PlusPdfPicker
                      defaultDocTitle={doc.title}
                      selectedOverride={overrideDoc}
                      onSelectOverride={handleOverrideChange}
                      placement="bottom"
                    />
                    <HistoryDrawer
                      featureType="full_summary"
                      activeDocId={effectiveDocId}
                      refreshTrigger={historyRefresh}
                      label="Summary History"
                      onSelect={(item: LearningHistoryDetail) => {
                        setFullSummary(item.answer_markdown);
                        setFullHistoryId(item.id);
                      }}
                    />
                    <button
                      onClick={() => handleFullSummary(true)}
                      disabled={fullBusy}
                      className="px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold hover:bg-slate-50"
                    >
                      Regenerate
                    </button>
                  </div>
                </div>
                {fullBusy ? (
                  <div className="py-12 flex flex-col items-center gap-2 text-xs text-slate-500">
                    <Loader2 className="w-6 h-6 animate-spin text-emerald-600" />
                    Synthesizing complete PDF across all units...
                  </div>
                ) : (
                  fullSummary && (
                    <>
                      <MarkdownRenderer content={fullSummary} onPageClick={jumpToPage} />
                      <DownloadPdfButton
                        title={`Full PDF Explanation - ${effectiveDocTitle}`}
                        featureType="full_summary"
                        subjectName={effectiveSubject}
                        topicName={effectiveDocTitle}
                        answerMarkdown={fullSummary}
                        historyId={fullHistoryId}
                      />
                    </>
                  )
                )}
              </div>
            )}

            {tab === "chat" && (
              <div className="flex flex-col h-full">
                {/* Previous Chats / Chat History Bar */}
                <div className="pb-2.5 mb-2.5 border-b border-slate-100 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const next = !showHistory;
                        setShowHistory(next);
                        if (next) loadChatSessions();
                      }}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                        showHistory
                          ? "bg-emerald-50 border-emerald-300 text-emerald-800"
                          : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      <History className="w-3.5 h-3.5 text-emerald-600" />
                      Previous Chats ({chatSessions.length})
                    </button>
                    {sessionId && (
                      <span className="text-[11px] text-emerald-700 font-medium truncate max-w-[170px]">
                        Viewing saved chat
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {sessionId && messages.length > 0 && !chatStreaming && (
                      <button
                        type="button"
                        onClick={() =>
                          downloadAuthenticatedPdf(
                            `/api/chat/sessions/${sessionId}/pdf`,
                            `${effectiveSubject || "LearnMate"}_chat_session`
                          ).catch((err) =>
                            setErrorMsg(err instanceof Error ? err.message : "Download failed")
                          )
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        title="Download this chat conversation as PDF"
                      >
                        <Download className="w-3.5 h-3.5 text-emerald-600" />
                        PDF
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={handleNewChat}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200 text-xs font-semibold hover:bg-emerald-100 transition-colors"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      New Chat
                    </button>
                  </div>
                </div>

                {/* Collapsible Chat History List */}
                {showHistory && (
                  <div className="mb-3 p-2.5 rounded-xl bg-slate-50 border border-slate-200 space-y-2 max-h-56 overflow-y-auto">
                    <div className="flex items-center justify-between px-1">
                      <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                        Chat History
                      </span>
                      <div className="flex items-center gap-1 text-[11px]">
                        <button
                          type="button"
                          onClick={() => setHistoryScope("doc")}
                          className={`px-2 py-0.5 rounded font-semibold ${
                            historyScope === "doc"
                              ? "bg-emerald-600 text-white"
                              : "text-slate-600 hover:bg-slate-200"
                          }`}
                        >
                          This PDF
                        </button>
                        <button
                          type="button"
                          onClick={() => setHistoryScope("all")}
                          className={`px-2 py-0.5 rounded font-semibold ${
                            historyScope === "all"
                              ? "bg-emerald-600 text-white"
                              : "text-slate-600 hover:bg-slate-200"
                          }`}
                        >
                          All PDFs
                        </button>
                      </div>
                    </div>

                    {sessionsLoading ? (
                      <div className="py-4 flex justify-center">
                        <Loader2 className="w-4 h-4 animate-spin text-emerald-600" />
                      </div>
                    ) : chatSessions.length === 0 ? (
                      <div className="py-3 text-center text-xs text-slate-500">
                        No previous chats yet. Ask a question below to save your first conversation!
                      </div>
                    ) : (
                      <div className="space-y-1">
                        {chatSessions.map((s) => {
                          const active = sessionId === s.id;
                          return (
                            <div
                              key={s.id}
                              onClick={() => handleSelectSession(s.id)}
                              className={`flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-xs cursor-pointer border transition-colors ${
                                active
                                  ? "bg-emerald-50 border-emerald-300 text-emerald-950"
                                  : "bg-white border-slate-200/80 text-slate-700 hover:border-emerald-300"
                              }`}
                            >
                              <div className="min-w-0 flex-1">
                                <div className="font-semibold truncate">{s.title}</div>
                                <div className="text-[10px] text-slate-500 flex items-center gap-1 mt-0.5">
                                  <Clock className="w-3 h-3" />
                                  {formatChatDate(s.updated_at)}
                                </div>
                              </div>
                              <div className="flex items-center gap-1 shrink-0">
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    downloadAuthenticatedPdf(
                                      `/api/chat/sessions/${s.id}/pdf`,
                                      s.title || "chat_history"
                                    ).catch((err) =>
                                      setErrorMsg(
                                        err instanceof Error ? err.message : "Download failed"
                                      )
                                    );
                                  }}
                                  title="Download chat as PDF"
                                  className="p-1 rounded text-slate-400 hover:text-emerald-700 hover:bg-emerald-50"
                                >
                                  <Download className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={(e) => handleDeleteSession(e, s.id)}
                                  title="Delete chat"
                                  className="p-1 rounded text-slate-400 hover:text-red-600 hover:bg-red-50"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}

                <div className="flex-1 space-y-3 overflow-y-auto pr-1 pb-3">
                  {messages.length === 0 && (
                    <div className="p-4 rounded-xl bg-emerald-50/70 border border-emerald-200 text-xs text-emerald-950 space-y-1.5">
                      <div className="font-bold">Ask anything naturally about this PDF!</div>
                      <div>Try: &ldquo;Explain Database Architecture simply&rdquo;, &ldquo;Explain in Tanglish&rdquo;, &ldquo;Give a 10 mark answer&rdquo;, or &ldquo;Compare 3NF and BCNF&rdquo;.</div>
                    </div>
                  )}
                  {messages.map((m, i) => (
                    <div
                      key={i}
                      className={`p-3.5 rounded-2xl text-sm ${
                        m.role === "user"
                          ? "bg-emerald-600 text-white ml-8"
                          : "bg-slate-50 border border-slate-200 mr-4"
                      }`}
                    >
                      {m.role === "user" ? (
                        <div>{m.content}</div>
                      ) : (
                        <>
                          {(m.detected_language || (m.citations && m.citations.length > 0)) && (
                            <div className="flex flex-wrap items-center gap-1.5 mb-2">
                              {m.detected_language && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-semibold">
                                  {m.detected_language}
                                </span>
                              )}
                              {m.citations?.map((pg) => (
                                <button
                                  key={pg}
                                  onClick={() => jumpToPage(pg)}
                                  className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] font-semibold text-slate-700 hover:border-emerald-400"
                                >
                                  p.{pg}
                                </button>
                              ))}
                              <VoiceControls
                                onTranscript={(t) => setChatInput(t)}
                                textToRead={m.content}
                              />
                            </div>
                          )}
                          {m.content ? (
                            <MarkdownRenderer content={m.content} onPageClick={jumpToPage} />
                          ) : (
                            <Loader2 className="w-4 h-4 animate-spin text-emerald-600" />
                          )}
                        </>
                      )}
                    </div>
                  ))}
                  <div ref={chatEndRef} />
                </div>

                <form onSubmit={handleSendChat} className="pt-2 border-t border-slate-100 flex gap-2 items-center">
                  <PlusPdfPicker
                    defaultDocTitle={doc.title}
                    selectedOverride={overrideDoc}
                    onSelectOverride={handleOverrideChange}
                    placement="top"
                  />
                  <VoiceControls onTranscript={(txt) => setChatInput(txt)} />
                  <input
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    placeholder={`Ask about ${effectiveDocTitle} (English, Tanglish, Tamil, Hindi...)`}
                    className="flex-1 px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
                  />
                  <button
                    type="submit"
                    disabled={chatStreaming || !chatInput.trim()}
                    className="p-2.5 rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <Send className="w-4 h-4" />
                  </button>
                </form>
              </div>
            )}

            {tab === "search_examples" && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <HistoryDrawer
                      featureType="topic_search"
                      activeDocId={effectiveDocId}
                      refreshTrigger={historyRefresh}
                      label="Search History"
                      onSelect={(item: LearningHistoryDetail) => {
                        setSearchQuery(item.question || "");
                        setSearchAnswer(item.answer_markdown);
                        setSearchHistoryId(item.id);
                        setSearchModeLabel("topic_search");
                      }}
                    />
                    <HistoryDrawer
                      featureType="real_world_examples"
                      activeDocId={effectiveDocId}
                      refreshTrigger={historyRefresh}
                      label="Examples History"
                      onSelect={(item: LearningHistoryDetail) => {
                        setSearchQuery(item.topic_name || item.question || "");
                        setSearchAnswer(item.answer_markdown);
                        setSearchHistoryId(item.id);
                        setSearchModeLabel("real_world_examples");
                      }}
                    />
                  </div>
                  <PlusPdfPicker
                    defaultDocTitle={doc.title}
                    selectedOverride={overrideDoc}
                    onSelectOverride={handleOverrideChange}
                    placement="bottom"
                  />
                </div>
                <form onSubmit={handleTopicSearch} className="space-y-3">
                  <input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Topic to search PDF or generate real-world example (e.g. Normalization)"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="submit"
                      disabled={searchBusy}
                      className="px-3.5 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
                    >
                      Search Complete PDF
                    </button>
                    <select
                      value={exampleDomain}
                      onChange={(e) => setExampleDomain(e.target.value)}
                      className="px-3 py-2 rounded-xl border border-slate-200 text-xs bg-white"
                    >
                      <option value="auto">Auto Real-World System</option>
                      <option value="College Management System">College Management System</option>
                      <option value="Banking System">Banking System</option>
                      <option value="Hospital Management System">Hospital Management System</option>
                      <option value="Online Shopping Application">Online Shopping App</option>
                      <option value="Railway Reservation System">Railway Reservation System</option>
                    </select>
                    <button
                      type="button"
                      onClick={handleRealWorldExamples}
                      disabled={searchBusy}
                      className="px-3.5 py-2 rounded-xl border border-emerald-600 text-emerald-700 text-xs font-semibold hover:bg-emerald-50"
                    >
                      Real-World Example
                    </button>
                  </div>
                </form>
                {searchBusy ? (
                  <Loader2 className="w-6 h-6 animate-spin text-emerald-600 mx-auto my-8" />
                ) : (
                  searchAnswer && (
                    <>
                      <MarkdownRenderer content={searchAnswer} onPageClick={jumpToPage} />
                      <DownloadPdfButton
                        title={
                          searchModeLabel === "real_world_examples"
                            ? `Real-World Examples: ${searchQuery || activeTopic?.title || effectiveDocTitle}`
                            : `Topic Search: ${searchQuery}`
                        }
                        featureType={searchModeLabel}
                        subjectName={effectiveSubject}
                        topicName={searchQuery || activeTopic?.title || ""}
                        question={searchQuery}
                        answerMarkdown={searchAnswer}
                        historyId={searchHistoryId}
                      />
                    </>
                  )
                )}
              </div>
            )}

            {tab === "marks" && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <HistoryDrawer
                    featureType="marks_answer"
                    activeDocId={effectiveDocId}
                    refreshTrigger={historyRefresh}
                    label="Marks Answer History"
                    onSelect={(item: LearningHistoryDetail) => {
                      setMarksQ(item.question || "");
                      setMarksAnswer(item.answer_markdown);
                      setMarksHistoryId(item.id);
                    }}
                  />
                  <PlusPdfPicker
                    defaultDocTitle={doc.title}
                    selectedOverride={overrideDoc}
                    onSelectOverride={handleOverrideChange}
                    placement="bottom"
                  />
                </div>
                <form onSubmit={handleQuickMarks} className="space-y-3">
                  <input
                    value={marksQ}
                    onChange={(e) => setMarksQ(e.target.value)}
                    placeholder={
                      activeTopic
                        ? `Question (default: ${activeTopic.title})`
                        : "Enter any exam question..."
                    }
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm"
                  />
                  <div className="flex items-center gap-3 flex-wrap">
                    <label className="text-xs font-semibold text-slate-700">Marks (any):</label>
                    <input
                      type="number"
                      min={1}
                      max={100}
                      value={marksVal}
                      onChange={(e) => setMarksVal(Number(e.target.value))}
                      className="w-24 px-3 py-2 rounded-xl border border-slate-200 text-sm font-bold text-emerald-800"
                    />
                    <div className="flex gap-1">
                      {[2, 6, 10, 13, 16].map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => setMarksVal(m)}
                          className={`px-2 py-1 rounded-lg text-xs font-semibold ${
                            marksVal === m
                              ? "bg-emerald-600 text-white"
                              : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {m}M
                        </button>
                      ))}
                    </div>
                    <button
                      type="submit"
                      disabled={marksBusy}
                      className="ml-auto px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
                    >
                      Generate
                    </button>
                  </div>
                </form>
                {marksBusy ? (
                  <Loader2 className="w-6 h-6 animate-spin text-emerald-600 mx-auto my-8" />
                ) : (
                  marksAnswer && (
                    <>
                      <MarkdownRenderer content={marksAnswer} onPageClick={jumpToPage} />
                      <DownloadPdfButton
                        title={`${marksVal}-Mark Answer: ${marksQ || activeTopic?.title || effectiveDocTitle}`}
                        featureType="marks_answer"
                        subjectName={effectiveSubject}
                        topicName={marksQ || activeTopic?.title || ""}
                        question={marksQ || activeTopic?.title || ""}
                        answerMarkdown={marksAnswer}
                        historyId={marksHistoryId}
                        metadata={{ marks: marksVal }}
                      />
                    </>
                  )
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {showEditor && (
        <StructureEditorModal
          doc={doc}
          onClose={() => setShowEditor(false)}
          onUpdated={loadDocument}
        />
      )}
    </div>
  );
}

export default function StudioPage() {
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center py-24">
          <Loader2 className="w-7 h-7 animate-spin text-emerald-600" />
        </div>
      }
    >
      <StudioContent />
    </Suspense>
  );
}
