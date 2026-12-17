"use client";

import React, { useState } from "react";
import { Plus, Trash2, Check, X, Edit3 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { DocumentDetail, TopicItem } from "@/lib/types";

interface StructureEditorModalProps {
  doc: DocumentDetail;
  onClose: () => void;
  onUpdated: () => Promise<void>;
}

export default function StructureEditorModal({
  doc,
  onClose,
  onUpdated,
}: StructureEditorModalProps) {
  const [newUnitTitle, setNewUnitTitle] = useState("");
  const [newUnitStart, setNewUnitStart] = useState(1);
  const [newUnitEnd, setNewUnitEnd] = useState(doc.page_count || 1);

  const [selectedUnitId, setSelectedUnitId] = useState(doc.units[0]?.id || "");
  const [newTopicTitle, setNewTopicTitle] = useState("");
  const [newTopicSubtopics, setNewTopicSubtopics] = useState("");
  const [newTopicStart, setNewTopicStart] = useState(1);
  const [newTopicEnd, setNewTopicEnd] = useState(doc.page_count || 1);

  const [editingTopic, setEditingTopic] = useState<TopicItem | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editStart, setEditStart] = useState(1);
  const [editEnd, setEditEnd] = useState(1);

  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const handleAddUnit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUnitTitle.trim()) return;
    setBusy(true);
    setErr("");
    try {
      await apiFetch(`/api/documents/${doc.id}/units`, {
        method: "POST",
        body: JSON.stringify({
          title: newUnitTitle.trim(),
          page_start: newUnitStart,
          page_end: newUnitEnd,
        }),
      });
      setNewUnitTitle("");
      await onUpdated();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Failed to add unit");
    } finally {
      setBusy(false);
    }
  };

  const handleAddTopic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedUnitId || !newTopicTitle.trim()) return;
    setBusy(true);
    setErr("");
    try {
      await apiFetch(`/api/documents/${doc.id}/topics`, {
        method: "POST",
        body: JSON.stringify({
          unit_id: selectedUnitId,
          title: newTopicTitle.trim(),
          subtopics: newTopicSubtopics
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
          page_start: newTopicStart,
          page_end: newTopicEnd,
        }),
      });
      setNewTopicTitle("");
      setNewTopicSubtopics("");
      await onUpdated();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Failed to add topic");
    } finally {
      setBusy(false);
    }
  };

  const startEdit = (t: TopicItem) => {
    setEditingTopic(t);
    setEditTitle(t.title);
    setEditStart(t.page_start);
    setEditEnd(t.page_end);
  };

  const saveEdit = async () => {
    if (!editingTopic) return;
    setBusy(true);
    setErr("");
    try {
      await apiFetch(`/api/documents/${doc.id}/topics/${editingTopic.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: editTitle,
          page_start: editStart,
          page_end: editEnd,
        }),
      });
      setEditingTopic(null);
      await onUpdated();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Failed to update topic");
    } finally {
      setBusy(false);
    }
  };

  const deleteTopic = async (topicId: string) => {
    setBusy(true);
    try {
      await apiFetch(`/api/documents/${doc.id}/topics/${topicId}`, { method: "DELETE" });
      await onUpdated();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Failed to delete topic");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-xl w-full max-w-3xl max-h-[90vh] flex flex-col">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              Review & Edit PDF Structure ({doc.page_count} Pages)
            </h2>
            <p className="text-xs text-slate-500">
              Indexed {doc.coverage_report?.pages_indexed ?? doc.pages_indexed} of {doc.page_count}{" "}
              pages • Add missing topics or adjust page ranges anytime.
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 overflow-y-auto space-y-6">
          {err && (
            <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">
              {err}
            </div>
          )}

          {/* Add Missing Topic */}
          <form
            onSubmit={handleAddTopic}
            className="p-4 rounded-xl bg-emerald-50/60 border border-emerald-200 space-y-3"
          >
            <div className="text-sm font-semibold text-emerald-900 flex items-center gap-1.5">
              <Plus className="w-4 h-4" /> Add Missing Topic
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <select
                value={selectedUnitId}
                onChange={(e) => setSelectedUnitId(e.target.value)}
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white text-sm"
              >
                {doc.units.map((u) => (
                  <option key={u.id} value={u.id}>
                    Unit {u.unit_number}: {u.title}
                  </option>
                ))}
              </select>
              <input
                type="text"
                placeholder="Topic Title (e.g. B+ Tree Indexing)"
                value={newTopicTitle}
                onChange={(e) => setNewTopicTitle(e.target.value)}
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white text-sm"
                required
              />
              <input
                type="text"
                placeholder="Subtopics (comma separated, optional)"
                value={newTopicSubtopics}
                onChange={(e) => setNewTopicSubtopics(e.target.value)}
                className="px-3 py-2 rounded-lg border border-slate-200 bg-white text-sm"
              />
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={doc.page_count || 999}
                  value={newTopicStart}
                  onChange={(e) => setNewTopicStart(Number(e.target.value))}
                  className="w-24 px-2.5 py-2 rounded-lg border border-slate-200 bg-white text-sm"
                  placeholder="Start"
                />
                <span className="text-xs text-slate-500">to</span>
                <input
                  type="number"
                  min={1}
                  max={doc.page_count || 999}
                  value={newTopicEnd}
                  onChange={(e) => setNewTopicEnd(Number(e.target.value))}
                  className="w-24 px-2.5 py-2 rounded-lg border border-slate-200 bg-white text-sm"
                  placeholder="End"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="ml-auto px-3.5 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
                >
                  Add Topic
                </button>
              </div>
            </div>
          </form>

          {/* Add New Unit */}
          <form
            onSubmit={handleAddUnit}
            className="p-4 rounded-xl bg-slate-50 border border-slate-200 flex flex-wrap items-center gap-2.5"
          >
            <input
              type="text"
              placeholder="New Unit / Chapter Title"
              value={newUnitTitle}
              onChange={(e) => setNewUnitTitle(e.target.value)}
              className="flex-1 min-w-[200px] px-3 py-2 rounded-lg border border-slate-200 bg-white text-sm"
            />
            <input
              type="number"
              min={1}
              value={newUnitStart}
              onChange={(e) => setNewUnitStart(Number(e.target.value))}
              className="w-20 px-2.5 py-2 rounded-lg border border-slate-200 bg-white text-sm"
            />
            <span className="text-xs text-slate-500">–</span>
            <input
              type="number"
              min={1}
              value={newUnitEnd}
              onChange={(e) => setNewUnitEnd(Number(e.target.value))}
              className="w-20 px-2.5 py-2 rounded-lg border border-slate-200 bg-white text-sm"
            />
            <button
              type="submit"
              disabled={busy}
              className="px-3.5 py-2 rounded-lg border border-emerald-600 text-emerald-700 text-xs font-semibold hover:bg-emerald-50"
            >
              + Add Unit
            </button>
          </form>

          {/* Existing Outline */}
          <div className="space-y-4">
            {doc.units.map((u) => (
              <div key={u.id} className="border border-slate-200 rounded-xl overflow-hidden">
                <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                  <span className="font-semibold text-sm text-slate-900">
                    Unit {u.unit_number}: {u.title}
                  </span>
                  <span className="text-xs text-slate-500">
                    pp. {u.page_start}–{u.page_end}
                  </span>
                </div>
                <div className="divide-y divide-slate-100">
                  {u.topics.map((t) => (
                    <div key={t.id} className="px-4 py-2.5 flex items-center justify-between gap-3">
                      {editingTopic?.id === t.id ? (
                        <div className="flex-1 flex flex-wrap items-center gap-2">
                          <input
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            className="flex-1 px-2.5 py-1.5 rounded border border-emerald-400 text-sm"
                          />
                          <input
                            type="number"
                            value={editStart}
                            onChange={(e) => setEditStart(Number(e.target.value))}
                            className="w-16 px-2 py-1.5 rounded border text-sm"
                          />
                          <input
                            type="number"
                            value={editEnd}
                            onChange={(e) => setEditEnd(Number(e.target.value))}
                            className="w-16 px-2 py-1.5 rounded border text-sm"
                          />
                          <button
                            onClick={saveEdit}
                            className="p-1.5 rounded bg-emerald-600 text-white"
                          >
                            <Check className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => setEditingTopic(null)}
                            className="p-1.5 rounded bg-slate-200 text-slate-700"
                          >
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                      ) : (
                        <>
                          <div>
                            <div className="text-sm font-medium text-slate-800">{t.title}</div>
                            <div className="text-xs text-slate-500">
                              Pages {t.page_start}–{t.page_end}
                              {t.is_user_edited && " • Edited"}
                            </div>
                          </div>
                          <div className="flex items-center gap-1">
                            <button
                              onClick={() => startEdit(t)}
                              className="p-1.5 rounded text-slate-500 hover:text-emerald-700 hover:bg-emerald-50"
                              title="Edit topic"
                            >
                              <Edit3 className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() => deleteTopic(t.id)}
                              className="p-1.5 rounded text-slate-400 hover:text-red-600 hover:bg-red-50"
                              title="Remove topic"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
