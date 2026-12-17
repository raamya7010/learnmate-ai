"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FileText,
  Loader2,
  PlayCircle,
  Trophy,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { DashboardData } from "@/lib/types";

export default function DashboardPage() {
  const { user } = useAuth();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<DashboardData>("/api/dashboard")
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="w-7 h-7 animate-spin text-emerald-600" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Welcome back, {user?.profile?.name || user?.full_name}
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            {user?.profile?.university
              ? `${user.profile.university} • ${user.profile.course || ""} ${
                  user.profile.semester ? `• Semester ${user.profile.semester}` : ""
                }`
              : "Track your uploaded subjects, topic progress, quizzes, and exam readiness."}
          </p>
        </div>
        <Link
          href="/documents"
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 shadow-sm"
        >
          <BookOpen className="w-4 h-4" />
          Upload New PDF
        </Link>
      </div>

      {/* Continue Learning Banner */}
      {data?.continue_learning && (
        <div className="p-5 rounded-2xl bg-gradient-to-r from-emerald-700 to-emerald-600 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-md">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-emerald-100">
              Resume Where You Stopped
            </div>
            <div className="text-lg font-bold mt-1">{data.continue_learning.topic_title}</div>
            <div className="text-sm text-emerald-100 mt-0.5">
              {data.continue_learning.document_title} • Pages {data.continue_learning.page_start}–
              {data.continue_learning.page_end}
            </div>
          </div>
          <Link
            href={`/studio/${data.continue_learning.document_id}?topic=${data.continue_learning.topic_id}`}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white text-emerald-800 text-sm font-bold hover:bg-emerald-50 shrink-0"
          >
            <PlayCircle className="w-4 h-4" />
            Continue Topic
          </Link>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-5 rounded-2xl border border-slate-200">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            UPLOADED SUBJECTS
            <FileText className="w-4 h-4 text-emerald-600" />
          </div>
          <div className="text-3xl font-extrabold text-slate-900 mt-2">
            {data?.total_documents ?? 0}
          </div>
          <div className="text-xs text-slate-500 mt-1">Private encrypted storage</div>
        </div>

        <div className="bg-white p-5 rounded-2xl border border-slate-200">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            TOPICS COMPLETED
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          </div>
          <div className="text-3xl font-extrabold text-slate-900 mt-2">
            {data?.completed_topics ?? 0}
            <span className="text-base font-semibold text-slate-400">
              {" "}
              / {data?.total_topics ?? 0}
            </span>
          </div>
          <div className="mt-2 h-1.5 bg-slate-100 rounded-full overflow-hidden">
            <div
              className="h-full bg-emerald-600 rounded-full"
              style={{ width: `${data?.overall_progress_pct ?? 0}%` }}
            />
          </div>
        </div>

        <div className="bg-white p-5 rounded-2xl border border-slate-200">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            AVERAGE QUIZ SCORE
            <Trophy className="w-4 h-4 text-emerald-600" />
          </div>
          <div className="text-3xl font-extrabold text-slate-900 mt-2">
            {data?.average_quiz_score ?? 0}%
          </div>
          <div className="text-xs text-slate-500 mt-1">
            Across {data?.quizzes_taken ?? 0} attempt(s)
          </div>
        </div>

        <div className="bg-white p-5 rounded-2xl border border-slate-200">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            WEAK TOPICS DETECTED
            <AlertTriangle className="w-4 h-4 text-amber-500" />
          </div>
          <div className="text-3xl font-extrabold text-slate-900 mt-2">
            {data?.weak_topics.length ?? 0}
          </div>
          <div className="text-xs text-slate-500 mt-1">Needs extra practice</div>
        </div>
      </div>

      {/* Subjects & Weak Topics Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-bold text-slate-900">Your Subject Progress</h2>
            <Link href="/documents" className="text-xs font-semibold text-emerald-700 hover:underline">
              Manage PDFs →
            </Link>
          </div>
          {!data?.subjects.length ? (
            <div className="py-10 text-center text-sm text-slate-500">
              No PDFs uploaded yet. Upload your first textbook or notes PDF to begin!
            </div>
          ) : (
            <div className="space-y-3">
              {data.subjects.map((s) => (
                <Link
                  key={s.document_id}
                  href={`/studio/${s.document_id}`}
                  className="block p-4 rounded-xl border border-slate-200 hover:border-emerald-300 hover:bg-emerald-50/30 transition-colors"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="font-semibold text-slate-900">{s.title}</div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        {s.subject_name || "Subject"} • {s.page_count} pages •{" "}
                        {s.completed_topics}/{s.total_topics} topics done
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-emerald-700">{s.progress_pct}%</span>
                      <ArrowRight className="w-4 h-4 text-slate-400" />
                    </div>
                  </div>
                  <div className="mt-2.5 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-emerald-600 rounded-full"
                      style={{ width: `${s.progress_pct}%` }}
                    />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 p-5">
          <h2 className="text-base font-bold text-slate-900 mb-4">Weak Topics to Focus On</h2>
          {!data?.weak_topics.length ? (
            <div className="py-8 text-center text-xs text-slate-500">
              Take quizzes or evaluate written answers to automatically detect weak topics.
            </div>
          ) : (
            <div className="space-y-2.5">
              {data.weak_topics.map((wt) => (
                <div
                  key={wt.topic}
                  className="p-3 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-between"
                >
                  <span className="text-sm font-medium text-amber-950">{wt.topic}</span>
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-200 text-amber-900">
                    {wt.occurrences}x missed
                  </span>
                </div>
              ))}
              <Link
                href="/quizzes"
                className="mt-3 block text-center py-2 rounded-xl bg-emerald-50 text-emerald-800 text-xs font-semibold hover:bg-emerald-100"
              >
                Build Last-Minute Revision Plan →
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
