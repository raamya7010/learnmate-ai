"use client";

import React, { useEffect, useState } from "react";
import { FileText, Loader2, Plus, Upload, X } from "lucide-react";
import { API_BASE_URL, apiFetch, getStoredToken } from "@/lib/api";
import { DocumentItem } from "@/lib/types";

interface PlusPdfPickerProps {
  defaultDocTitle?: string;
  selectedOverride: DocumentItem | null;
  onSelectOverride: (doc: DocumentItem | null) => void;
  placement?: "top" | "bottom";
}

const MAX_MB = 50;

export default function PlusPdfPicker({
  defaultDocTitle,
  selectedOverride,
  onSelectOverride,
  placement = "top",
}: PlusPdfPickerProps) {
  const [open, setOpen] = useState(false);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [err, setErr] = useState("");

  const fetchReadyDocs = async () => {
    setLoading(true);
    try {
      const list = await apiFetch<DocumentItem[]>("/api/documents");
      setDocs(list.filter((d) => d.status === "ready"));
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) fetchReadyDocs();
  }, [open]);

  const handleQuickUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setErr("");
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setErr("Only .pdf files are supported.");
      return;
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      setErr(`PDF exceeds ${MAX_MB} MB limit.`);
      return;
    }

    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("title", file.name.replace(/\.pdf$/i, ""));
      form.append("subject_name", "");
      const token = getStoredToken();
      const resp = await fetch(`${API_BASE_URL}/api/documents/upload`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        credentials: "include",
        body: form,
      });
      if (!resp.ok) {
        const eb = await resp.json().catch(() => ({}));
        throw new Error(eb.detail || "Upload failed");
      }
      const created: DocumentItem = await resp.json();

      // Poll until ready
      let readyDoc = created;
      for (let i = 0; i < 25; i++) {
        if (readyDoc.status === "ready") break;
        if (readyDoc.status === "failed") {
          throw new Error(readyDoc.error_message || "PDF indexing failed");
        }
        await new Promise((r) => setTimeout(r, 2000));
        readyDoc = await apiFetch<DocumentItem>(`/api/documents/${created.id}`);
      }
      if (readyDoc.status !== "ready") {
        throw new Error("PDF saved to My PDFs and is still indexing. Select it once ready.");
      }
      onSelectOverride(readyDoc);
      setOpen(false);
    } catch (ex: unknown) {
      setErr(ex instanceof Error ? ex.message : "Upload failed");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  return (
    <div className="relative inline-flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        title="Optional: Upload or pick another PDF from My PDFs"
        className={`inline-flex items-center justify-center w-8 h-8 rounded-xl border text-xs font-bold transition-colors ${
          selectedOverride
            ? "bg-emerald-600 border-emerald-600 text-white"
            : "bg-white border-slate-200 text-slate-700 hover:bg-emerald-50 hover:border-emerald-300"
        }`}
      >
        <Plus className="w-4 h-4" />
      </button>

      {selectedOverride ? (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-900 text-[11px] font-semibold max-w-[240px]">
          <FileText className="w-3 h-3 shrink-0" />
          <span className="truncate">Using: {selectedOverride.title}</span>
          <button
            type="button"
            onClick={() => onSelectOverride(null)}
            title="Remove additional PDF and return to default"
            className="p-0.5 rounded-full hover:bg-emerald-200"
          >
            <X className="w-3 h-3" />
          </button>
        </span>
      ) : (
        defaultDocTitle && (
          <span className="text-[11px] text-slate-500 truncate max-w-[200px]">
            Default: {defaultDocTitle}
          </span>
        )
      )}

      {open && (
        <div
          className={`absolute left-0 ${
            placement === "top" ? "bottom-full mb-2" : "top-full mt-2"
          } z-40 w-80 bg-white rounded-2xl border border-slate-200 shadow-xl p-3 space-y-3`}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-slate-900">
              Switch or Upload PDF (Optional)
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="p-1 rounded hover:bg-slate-100 text-slate-500"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          {err && <div className="text-[11px] text-red-600">{err}</div>}

          <label className="flex items-center justify-center gap-2 px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold cursor-pointer hover:bg-emerald-100">
            {uploading ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Uploading &amp; Indexing...
              </>
            ) : (
              <>
                <Upload className="w-3.5 h-3.5" />
                Upload New PDF to My PDFs
              </>
            )}
            <input
              type="file"
              accept=".pdf,application/pdf"
              disabled={uploading}
              onChange={handleQuickUpload}
              className="hidden"
            />
          </label>

          <div className="space-y-1 max-h-44 overflow-y-auto">
            <div className="text-[10px] font-bold uppercase text-slate-400 px-1">
              Select from My PDFs
            </div>
            {selectedOverride && (
              <button
                type="button"
                onClick={() => {
                  onSelectOverride(null);
                  setOpen(false);
                }}
                className="w-full text-left px-2.5 py-1.5 rounded-lg text-xs text-emerald-700 font-semibold hover:bg-emerald-50"
              >
                ↩ Use Default PDF ({defaultDocTitle || "Primary"})
              </button>
            )}
            {loading ? (
              <div className="py-3 flex justify-center">
                <Loader2 className="w-4 h-4 animate-spin text-emerald-600" />
              </div>
            ) : docs.length === 0 ? (
              <div className="text-xs text-slate-400 px-1 py-2">No ready PDFs found.</div>
            ) : (
              docs.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => {
                    onSelectOverride(d);
                    setOpen(false);
                  }}
                  className={`w-full text-left px-2.5 py-2 rounded-lg text-xs flex items-center justify-between gap-2 ${
                    selectedOverride?.id === d.id
                      ? "bg-emerald-600 text-white font-semibold"
                      : "hover:bg-slate-50 text-slate-700"
                  }`}
                >
                  <span className="truncate">{d.title}</span>
                  <span className="text-[10px] opacity-75 shrink-0">{d.page_count}p</span>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
