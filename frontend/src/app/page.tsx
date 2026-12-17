"use client";

import React from "react";
import Link from "next/link";
import {
  ArrowRight,
  BookOpenCheck,
  BrainCircuit,
  FileLock2,
  Globe2,
  GraduationCap,
  Layers,
  Sparkles,
  Target,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

const features = [
  {
    icon: BookOpenCheck,
    title: "Deep Full-PDF & Topic Understanding",
    desc: "Upload 200+ page textbooks and notes. LearnMate AI maps every Unit, Chapter, Topic, table, and diagram with exact page citations and lets you resume right where you stopped.",
  },
  {
    icon: Globe2,
    title: "Automatic Multilingual & Tanglish AI",
    desc: "Ask doubts naturally in English, Tamil, Tanglish, Hindi, Malayalam, or Telugu. Switch languages anytime across explanations, chat, and exam answers.",
  },
  {
    icon: GraduationCap,
    title: "Dynamic Marks & Genuine PYQ Prep",
    desc: "Request 2, 6, 10, 13, 16, or any custom mark answers. Search verified previous-year university papers with real source links—never fake AI questions.",
  },
  {
    icon: BrainCircuit,
    title: "AI Answer Evaluator & Weak Topics",
    desc: "Submit practice answers for instant grading, missing keyword detection, AI quizzes, YouTube recommendations, and a Last-Minute Revision Planner.",
  },
  {
    icon: Layers,
    title: "Real-World Practical Scenarios",
    desc: "Connect tough concepts to College, Banking, Hospital, Railway, and E-Commerce systems—always labeled separately from original PDF text.",
  },
  {
    icon: FileLock2,
    title: "Private Student PDFs & Persistent Progress",
    desc: "Every uploaded PDF stays private to your account in encrypted cloud storage, with your study progress and chats saved persistently.",
  },
];

export default function LandingPage() {
  const { user } = useAuth();

  return (
    <div className="min-h-screen bg-white text-slate-900">
      {/* Header */}
      <header className="border-b border-slate-100 sticky top-0 z-30 bg-white/90 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center shadow-sm">
              <Sparkles className="w-5 h-5" />
            </div>
            <span className="text-lg font-extrabold tracking-tight text-slate-900">
              LearnMate <span className="text-emerald-600">AI</span>
            </span>
          </div>
          <div className="flex items-center gap-3">
            {user ? (
              <Link
                href="/dashboard"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 transition-colors"
              >
                Open Dashboard <ArrowRight className="w-4 h-4" />
              </Link>
            ) : (
              <>
                <Link
                  href="/auth"
                  className="px-4 py-2 rounded-xl text-sm font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
                >
                  Sign In
                </Link>
                <Link
                  href="/auth?mode=register"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 transition-colors shadow-sm"
                >
                  Get Started Free <ArrowRight className="w-4 h-4" />
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden bg-gradient-to-b from-emerald-50/80 via-white to-white pt-16 pb-20">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 text-center">
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-emerald-100 text-emerald-800 text-xs font-semibold mb-6">
            <Target className="w-3.5 h-3.5" />
            Built for College Students & Semester Exam Mastery
          </div>
          <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight text-slate-900 leading-[1.12]">
            Upload Your PDF.
            <br />
            <span className="text-emerald-600">Master Every Topic</span> &amp; Ace Exams.
          </h1>
          <p className="mt-5 text-base sm:text-lg text-slate-600 max-w-2xl mx-auto leading-relaxed">
            Upload Your PDF • Understand Every Topic • Prepare for Exams • Learn Smarter.
            Deep unit-by-unit explanations with page citations, Tanglish &amp; multilingual AI chat,
            custom-marks answers, quizzes, and personalized revision plans.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-4">
            <Link
              href={user ? "/documents" : "/auth?mode=register"}
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl bg-emerald-600 text-white font-semibold hover:bg-emerald-700 transition-all shadow-md shadow-emerald-600/20"
            >
              Start Studying Free <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              href="/auth"
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl border border-slate-200 bg-white text-slate-800 font-semibold hover:bg-slate-50 transition-colors"
            >
              Student Login
            </Link>
          </div>
        </div>
      </section>

      {/* Feature Grid */}
      <section className="py-16 bg-slate-50/70 border-t border-slate-100">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-12">
            <h2 className="text-2xl sm:text-3xl font-bold text-slate-900">
              Everything You Need for Complete Subject Mastery
            </h2>
            <p className="mt-2 text-sm text-slate-600">
              Powered by Google Gemini multimodal AI, private PDF storage, and hybrid RAG.
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map((f) => {
              const Icon = f.icon;
              return (
                <div
                  key={f.title}
                  className="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs hover:border-emerald-300 transition-colors"
                >
                  <div className="w-11 h-11 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center mb-4">
                    <Icon className="w-5 h-5" />
                  </div>
                  <h3 className="text-base font-bold text-slate-900 mb-2">{f.title}</h3>
                  <p className="text-sm text-slate-600 leading-relaxed">{f.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      <footer className="py-8 border-t border-slate-100 text-center text-xs text-slate-500 bg-white">
        LearnMate AI • Generative AI-Powered Smart Learning &amp; Exam Preparation Platform
      </footer>
    </div>
  );
}
