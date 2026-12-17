"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2, Sparkles } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import WakeUpBanner from "@/components/WakeUpBanner";

function AuthFormContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, login, register, updateProfile } = useAuth();

  const [mode, setMode] = useState<"login" | "register">(
    searchParams.get("mode") === "register" ? "register" : "login"
  );
  const [step, setStep] = useState<"auth" | "onboarding">("auth");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");

  // Academic onboarding fields
  const [university, setUniversity] = useState("");
  const [college, setCollege] = useState("");
  const [department, setDepartment] = useState("");
  const [course, setCourse] = useState("");
  const [regulation, setRegulation] = useState("");
  const [semester, setSemester] = useState("");
  const [academicYear, setAcademicYear] = useState("2026-2027");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (user && step === "auth") {
      router.replace("/dashboard");
    }
  }, [user, step, router]);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "login") {
        await login(email, password);
        router.push("/dashboard");
      } else {
        await register(email, password, fullName);
        setStep("onboarding");
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  const handleOnboardingSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await updateProfile({
        name: fullName,
        university,
        college,
        department,
        course,
        regulation,
        semester,
        academic_year: academicYear,
      });
      router.push("/dashboard");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not save profile");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-white to-slate-50 flex flex-col">
      <WakeUpBanner />
      <div className="flex-1 flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-lg p-7">
          <div className="flex items-center gap-2.5 mb-6">
            <div className="w-10 h-10 rounded-xl bg-emerald-600 text-white flex items-center justify-center">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900">LearnMate AI</h1>
              <p className="text-xs text-slate-500">Smart Learning &amp; Exam Preparation</p>
            </div>
          </div>

          {error && (
            <div className="mb-4 p-3 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
              {error}
            </div>
          )}

          {step === "auth" ? (
            <>
              <div className="grid grid-cols-2 p-1 rounded-xl bg-slate-100 mb-5">
                <button
                  type="button"
                  onClick={() => {
                    setMode("login");
                    setError("");
                  }}
                  className={`py-2 rounded-lg text-sm font-semibold transition-colors ${
                    mode === "login" ? "bg-white text-emerald-700 shadow-xs" : "text-slate-600"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("register");
                    setError("");
                  }}
                  className={`py-2 rounded-lg text-sm font-semibold transition-colors ${
                    mode === "register" ? "bg-white text-emerald-700 shadow-xs" : "text-slate-600"
                  }`}
                >
                  Create Account
                </button>
              </div>

              <form onSubmit={handleAuthSubmit} className="space-y-4">
                {mode === "register" && (
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Full Name
                    </label>
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="e.g. Ananya Krishnan"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                )}
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Email Address
                  </label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="student@college.edu"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Password
                  </label>
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Minimum 6 characters"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full py-2.5 rounded-xl bg-emerald-600 text-white font-semibold text-sm hover:bg-emerald-700 disabled:opacity-50 inline-flex items-center justify-center gap-2"
                >
                  {busy && <Loader2 className="w-4 h-4 animate-spin" />}
                  {mode === "login" ? "Sign In" : "Continue to Academic Profile"}
                </button>
              </form>
            </>
          ) : (
            <form onSubmit={handleOnboardingSubmit} className="space-y-3.5">
              <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
                Complete your academic details so LearnMate AI tailors exam answers and PYQ searches
                to your syllabus.
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <input
                  placeholder="University (e.g. Anna University)"
                  value={university}
                  onChange={(e) => setUniversity(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
                <input
                  placeholder="College Name"
                  value={college}
                  onChange={(e) => setCollege(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
                <input
                  placeholder="Department (e.g. CSE / ECE)"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
                <input
                  placeholder="Course (e.g. B.E. / B.Tech)"
                  value={course}
                  onChange={(e) => setCourse(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
                <input
                  placeholder="Regulation (e.g. R2021)"
                  value={regulation}
                  onChange={(e) => setRegulation(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
                <input
                  placeholder="Semester (e.g. 5)"
                  value={semester}
                  onChange={(e) => setSemester(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-slate-200 text-sm"
                />
              </div>
              <input
                placeholder="Academic Year (e.g. 2026-2027)"
                value={academicYear}
                onChange={(e) => setAcademicYear(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm"
              />
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="submit"
                  disabled={busy}
                  className="flex-1 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700"
                >
                  Save &amp; Enter Dashboard
                </button>
                <button
                  type="button"
                  onClick={() => router.push("/dashboard")}
                  className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  Skip
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}

export default function AuthPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-slate-50">
          <Loader2 className="w-6 h-6 animate-spin text-emerald-600" />
        </div>
      }
    >
      <AuthFormContent />
    </Suspense>
  );
}
