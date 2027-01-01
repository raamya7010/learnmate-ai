"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  BookOpen,
  Edit3,
  FileText,
  Loader2,
  Lock,
  RefreshCw,
  Trash2,
  Upload,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { API_BASE_URL, apiFetch, formatRelativeDate, getStoredToken } from "@/lib/api";
import { DocumentDetail, DocumentItem } from "@/lib/types";
import StructureEditorModal from "@/components/StructureEditorModal";

const MAX_MB = 50;

export default function DocumentsPage() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [subjectName, setSubjectName] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [editingDoc, setEditingDoc] = useState<DocumentDetail | null>(null);

  const fetchDocs = useCallback(async () => {
    try {
      const list = await apiFetch<DocumentItem[]>("/api/documents");
      setDocs(list);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to load documents");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchDocs();
  }, [fetchDocs]);

  // Poll while any document is indexing
  useEffect(() => {
    const hasIndexing = docs.some((d) => d.status === "indexing" || d.status === "pending");
    if (!hasIndexing) return;
    const t = setInterval(fetchDocs, 3000);
    return () => clearInterval(t);
  }, [docs, fetchDocs]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setError("");
    setSuccessMsg("");

    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Please select a valid .pdf file.");
      return;
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`PDF exceeds the ${MAX_MB} MB upload limit.`);
      return;
    }

    setUploading(true);
    try {
      // Try Backblaze B2 pre-signed private upload first if enabled on backend
      const presign = await apiFetch<{
        document_id: string;
        storage_backend: string;
        presigned_put_url: string | null;
      }>("/api/documents/presign-upload", {
        method: "POST",
        body: JSON.stringify({
          filename: file.name,
          file_size_bytes: file.size,
          title: title.trim() || file.name.replace(/\.pdf$/i, ""),
          subject_name: subjectName.trim(),
        }),
      });

      let uploadedViaPresign = false;
      if (presign.storage_backend === "b2" && presign.presigned_put_url) {
        try {
          const putResp = await fetch(presign.presigned_put_url, {
            method: "PUT",
            headers: { "Content-Type": "application/pdf" },
            body: file,
          });
          if (putResp.ok) {
            await apiFetch("/api/documents/complete-upload", {
              method: "POST",
              body: JSON.stringify({ document_id: presign.document_id }),
            });
            uploadedViaPresign = true;
          }
        } catch {
          // Fall back to authenticated multipart upload if B2 CORS isn't configured for direct PUT
        }
      }

      if (!uploadedViaPresign) {
        // Delete pending record if presign created one, then upload via multipart endpoint
        try {
          await apiFetch(`/api/documents/${presign.document_id}`, { method: "DELETE" });
        } catch {
          // ignore
        }

        const form = new FormData();
        form.append("file", file);
        form.append("title", title.trim() || file.name.replace(/\.pdf$/i, ""));
        form.append("subject_name", subjectName.trim());

        const token = getStoredToken();
        const resp = await fetch(`${API_BASE_URL}/api/documents/upload`, {
          method: "POST",
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          credentials: "include",
          body: form,
        });
        if (!resp.ok) {
          const errBody = await resp.json().catch(() => ({}));
          throw new Error(errBody.detail || "Upload failed");
        }
      }

      setFile(null);
      setTitle("");
      setSubjectName("");
      setSuccessMsg("PDF uploaded securely to private storage! Indexing structure and pages...");
      await fetchDocs();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const openEditor = async (docId: string) => {
    const detail = await apiFetch<DocumentDetail>(`/api/documents/${docId}`);
    setEditingDoc(detail);
  };

  const handleDelete = async (docId: string) => {
    await apiFetch(`/api/documents/${docId}`, { method: "DELETE" });
    setConfirmDeleteId(null);
    await fetchDocs();
  };

  const handleReindex = async (docId: string) => {
    await apiFetch(`/api/documents/${docId}/reindex`, { method: "POST" });
    await fetchDocs();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">My PDFs – Persistent Library</h1>
        <p className="text-sm text-slate-500 mt-1 flex items-center gap-1.5">
          <Lock className="w-3.5 h-3.5 text-emerald-600" />
          Every uploaded textbook and note is saved privately to your account—reopen any PDF anytime.
        </p>
      </div>

      {/* Upload Card */}
      <form
        onSubmit={handleUpload}
        className="bg-white rounded-2xl border border-slate-200 p-6 space-y-4"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <Upload className="w-4 h-4 text-emerald-600" />
            Upload Subject Textbook or Notes (PDF up to {MAX_MB} MB)
          </h2>
        </div>

        {error && (
          <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
            {error}
          </div>
        )}
        {successMsg && (
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 font-medium">
            {successMsg}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <input
            type="text"
            placeholder="Document Title (e.g. DBMS Complete Textbook)"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
          />
          <input
            type="text"
            placeholder="Subject Name (e.g. Database Management Systems)"
            value={subjectName}
            onChange={(e) => setSubjectName(e.target.value)}
            className="px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
          />
          <input
            type="file"
            accept=".pdf,application/pdf"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            required
            className="text-sm text-slate-600 file:mr-3 file:py-2 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-emerald-50 file:text-emerald-700 hover:file:bg-emerald-100"
          />
        </div>

        <button
          type="submit"
          disabled={uploading || !file}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 disabled:opacity-50"
        >
          {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
          {uploading ? "Uploading Privately..." : "Upload & Analyze Complete PDF"}
        </button>
      </form>

      {/* Document List */}
      {loading ? (
        <div className="flex justify-center py-12">
          <Loader2 className="w-6 h-6 animate-spin text-emerald-600" />
        </div>
      ) : docs.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-12 text-center text-sm text-slate-500">
          No PDFs uploaded yet. Upload a PDF above to generate Units, Topics, AI explanations, and
          exam prep materials.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {docs.map((doc) => (
            <div
              key={doc.id}
              className="bg-white rounded-2xl border border-slate-200 p-5 flex flex-col justify-between gap-4"
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center shrink-0">
                      <FileText className="w-5 h-5" />
                    </div>
                    <div>
                      <h3 className="font-bold text-slate-900">{doc.title}</h3>
                      <p className="text-xs text-slate-500">
                        {doc.subject_name || doc.original_filename} •{" "}
                        {doc.page_count ? `${doc.page_count} pages • ` : ""}
                        {(doc.file_size_bytes / (1024 * 1024)).toFixed(2)} MB
                      </p>
                      <p className="text-[11px] text-slate-400 mt-0.5">
                        Uploaded {formatRelativeDate(doc.created_at)}
                      </p>
                    </div>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold ${
                      doc.status === "ready"
                        ? "bg-emerald-100 text-emerald-800"
                        : doc.status === "failed"
                        ? "bg-red-100 text-red-700"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {doc.status === "ready" ? (
                      <CheckCircle2 className="w-3 h-3" />
                    ) : doc.status === "failed" ? (
                      <AlertCircle className="w-3 h-3" />
                    ) : (
                      <Loader2 className="w-3 h-3 animate-spin" />
                    )}
                    {doc.status === "indexing"
                      ? `Indexing ${doc.pages_indexed}/${doc.page_count || "?"}`
                      : doc.status}
                  </span>
                </div>

                {doc.status === "ready" && doc.coverage_report && (
                  <div className="mt-4 p-3 rounded-xl bg-slate-50 border border-slate-100 text-xs text-slate-600 space-y-1">
                    <div className="font-semibold text-slate-800">
                      Coverage: {doc.coverage_report.pages_indexed}/{doc.page_count} pages •{" "}
                      {doc.coverage_report.units_count} Units • {doc.total_topics} Topics
                    </div>
                    <div>
                      Progress: {doc.completed_topics}/{doc.total_topics} topics completed •{" "}
                      {doc.coverage_report.diagram_pages_count || 0} diagram page(s) •{" "}
                      {doc.coverage_report.scanned_pages_count || 0} scanned page(s)
                    </div>
                  </div>
                )}

                {doc.error_message && (
                  <div className="mt-3 p-2.5 rounded-lg bg-red-50 text-xs text-red-700">
                    {doc.error_message}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
                {doc.status === "ready" && (
                  <>
                    <Link
                      href={`/studio/${doc.id}`}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
                    >
                      <BookOpen className="w-3.5 h-3.5" />
                      Open Learning Studio
                    </Link>
                    <button
                      onClick={() => openEditor(doc.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                      Review / Edit Topics
                    </button>
                  </>
                )}
                <button
                  onClick={() => handleReindex(doc.id)}
                  className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-medium text-slate-600 hover:bg-slate-50"
                  title="Re-index PDF"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
                {confirmDeleteId === doc.id ? (
                  <div className="ml-auto flex items-center gap-1.5">
                    <button
                      onClick={() => handleDelete(doc.id)}
                      className="px-2.5 py-1.5 rounded-lg bg-red-600 text-white text-xs font-semibold hover:bg-red-700"
                    >
                      Confirm Delete
                    </button>
                    <button
                      onClick={() => setConfirmDeleteId(null)}
                      className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-600 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => setConfirmDeleteId(doc.id)}
                    className="ml-auto inline-flex items-center gap-1 px-2.5 py-2 rounded-xl border border-slate-200 text-xs font-medium text-red-600 hover:bg-red-50"
                    title="Delete private PDF"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {editingDoc && (
        <StructureEditorModal
          doc={editingDoc}
          onClose={() => setEditingDoc(null)}
          onUpdated={async () => {
            const refreshed = await apiFetch<DocumentDetail>(`/api/documents/${editingDoc.id}`);
            setEditingDoc(refreshed);
            await fetchDocs();
          }}
        />
      )}
    </div>
  );
}
