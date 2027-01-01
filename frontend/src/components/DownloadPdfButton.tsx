"use client";

import React, { useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { downloadAuthenticatedPdf } from "@/lib/api";

interface DownloadPdfButtonProps {
  title: string;
  featureType: string;
  subjectName?: string;
  topicName?: string;
  question?: string | null;
  answerMarkdown: string;
  historyId?: string | null;
  metadata?: Record<string, unknown>;
  disabled?: boolean;
}

export default function DownloadPdfButton({
  title,
  featureType,
  subjectName = "",
  topicName = "",
  question = null,
  answerMarkdown,
  historyId = null,
  metadata = {},
  disabled = false,
}: DownloadPdfButtonProps) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  if (!answerMarkdown || !answerMarkdown.trim()) return null;

  const handleExport = async () => {
    setBusy(true);
    setErr("");
    try {
      const filename = `${subjectName || "LearnMate"}_${topicName || title}`;
      if (historyId) {
        await downloadAuthenticatedPdf(`/api/history/${historyId}/pdf`, filename);
      } else {
        await downloadAuthenticatedPdf("/api/history/export-pdf", filename, {
          method: "POST",
          body: JSON.stringify({
            title,
            feature_type: featureType,
            subject_name: subjectName,
            topic_name: topicName,
            question,
            answer_markdown: answerMarkdown,
            metadata,
          }),
        });
      }
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Download failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pt-3 mt-3 border-t border-slate-100 flex items-center justify-between gap-2">
      {err ? <span className="text-xs text-red-600">{err}</span> : <span />}
      <button
        type="button"
        onClick={handleExport}
        disabled={disabled || busy}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-200 bg-emerald-50/70 text-emerald-800 text-xs font-semibold hover:bg-emerald-100 disabled:opacity-50 transition-colors"
        title="Download formatted answer as PDF"
      >
        {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
        Download PDF
      </button>
    </div>
  );
}
