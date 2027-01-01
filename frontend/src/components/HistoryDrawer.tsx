"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Clock, Download, History, Loader2, Trash2 } from "lucide-react";
import { apiFetch, downloadAuthenticatedPdf, formatRelativeDate } from "@/lib/api";
import {
  LearningFeatureType,
  LearningHistoryDetail,
  LearningHistoryItem,
} from "@/lib/types";

interface HistoryDrawerProps {
  featureType: LearningFeatureType;
  activeDocId: string | null;
  refreshTrigger?: number;
  label?: string;
  onSelect: (item: LearningHistoryDetail) => void;
}

export default function HistoryDrawer({
  featureType,
  activeDocId,
  refreshTrigger = 0,
  label = "History",
  onSelect,
}: HistoryDrawerProps) {
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<"doc" | "all">(activeDocId ? "doc" : "all");
  const [items, setItems] = useState<LearningHistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!activeDocId && scope === "doc") setScope("all");
  }, [activeDocId, scope]);

  const loadItems = useCallback(async () => {
    setLoading(true);
    setErr("");
    try {
      const params = new URLSearchParams({ feature_type: featureType });
      if (scope === "doc" && activeDocId) {
        params.set("document_id", activeDocId);
      }
      const list = await apiFetch<LearningHistoryItem[]>(`/api/history?${params.toString()}`);
      setItems(list);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Could not load history");
    } finally {
      setLoading(false);
    }
  }, [featureType, scope, activeDocId]);

  useEffect(() => {
    loadItems();
  }, [loadItems, refreshTrigger]);

  const handleOpenItem = async (id: string) => {
    setErr("");
    try {
      const detail = await apiFetch<LearningHistoryDetail>(`/api/history/${id}`);
      onSelect(detail);
      setOpen(false);
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Could not reopen item");
    }
  };

  const handleDownload = async (e: React.MouseEvent, item: LearningHistoryItem) => {
    e.stopPropagation();
    setDownloadingId(item.id);
    setErr("");
    try {
      await downloadAuthenticatedPdf(
        `/api/history/${item.id}/pdf`,
        `${item.subject_name || "LearnMate"}_${item.topic_name || item.title}`
      );
    } catch (ex: unknown) {
      setErr(ex instanceof Error ? ex.message : "Download failed");
    } finally {
      setDownloadingId(null);
    }
  };

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    try {
      await apiFetch(`/api/history/${id}`, { method: "DELETE" });
      setItems((prev) => prev.filter((i) => i.id !== id));
    } catch {
      // ignore
    }
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => {
            const next = !open;
            setOpen(next);
            if (next) loadItems();
          }}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
            open
              ? "bg-emerald-50 border-emerald-300 text-emerald-800"
              : "bg-white border-slate-200 text-slate-700 hover:bg-slate-50"
          }`}
        >
          <History className="w-3.5 h-3.5 text-emerald-600" />
          {label} ({items.length})
        </button>
      </div>

      {open && (
        <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2 max-h-60 overflow-y-auto">
          <div className="flex items-center justify-between px-1">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Saved {label}
            </span>
            {activeDocId && (
              <div className="flex items-center gap-1 text-[11px]">
                <button
                  type="button"
                  onClick={() => setScope("doc")}
                  className={`px-2 py-0.5 rounded font-semibold ${
                    scope === "doc"
                      ? "bg-emerald-600 text-white"
                      : "text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  This PDF
                </button>
                <button
                  type="button"
                  onClick={() => setScope("all")}
                  className={`px-2 py-0.5 rounded font-semibold ${
                    scope === "all"
                      ? "bg-emerald-600 text-white"
                      : "text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  All PDFs
                </button>
              </div>
            )}
          </div>

          {err && <div className="text-xs text-red-600 px-1">{err}</div>}

          {loading ? (
            <div className="py-4 flex justify-center">
              <Loader2 className="w-4 h-4 animate-spin text-emerald-600" />
            </div>
          ) : items.length === 0 ? (
            <div className="py-3 text-center text-xs text-slate-500">
              No saved history yet. Generated results are saved automatically.
            </div>
          ) : (
            <div className="space-y-1.5">
              {items.map((item) => (
                <div
                  key={item.id}
                  onClick={() => handleOpenItem(item.id)}
                  className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-white border border-slate-200/80 hover:border-emerald-300 cursor-pointer text-xs transition-colors"
                >
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold text-slate-900 truncate">{item.title}</div>
                    <div className="text-[10px] text-slate-500 flex flex-wrap items-center gap-1.5 mt-0.5">
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {formatRelativeDate(item.updated_at)}
                      </span>
                      {item.document_title && (
                        <span className="px-1.5 py-0.2 rounded bg-slate-100 text-slate-600 truncate max-w-[160px]">
                          {item.document_title}
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={(e) => handleDownload(e, item)}
                      disabled={downloadingId === item.id}
                      title="Download PDF"
                      className="p-1.5 rounded text-slate-500 hover:text-emerald-700 hover:bg-emerald-50"
                    >
                      {downloadingId === item.id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Download className="w-3.5 h-3.5" />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={(e) => handleDelete(e, item.id)}
                      title="Delete history item"
                      className="p-1.5 rounded text-slate-400 hover:text-red-600 hover:bg-red-50"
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
    </div>
  );
}
