"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Save } from "lucide-react";
import { useAuth } from "@/lib/auth-context";

export default function ProfilePage() {
  const { user, updateProfile } = useAuth();

  const [form, setForm] = useState({
    name: "",
    university: "",
    college: "",
    department: "",
    course: "",
    regulation: "",
    semester: "",
    academic_year: "",
    preferred_language: "auto",
  });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (user?.profile) {
      setForm({
        name: user.profile.name || user.full_name || "",
        university: user.profile.university || "",
        college: user.profile.college || "",
        department: user.profile.department || "",
        course: user.profile.course || "",
        regulation: user.profile.regulation || "",
        semester: user.profile.semester || "",
        academic_year: user.profile.academic_year || "",
        preferred_language: user.profile.preferred_language || "auto",
      });
    }
  }, [user]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSaved(false);
    try {
      await updateProfile(form);
      setSaved(true);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Student Academic Profile</h1>
        <p className="text-sm text-slate-500 mt-1">
          Your university, regulation, and semester details help LearnMate AI tailor exam answers
          and search for matching previous-year question papers.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="bg-white rounded-2xl border border-slate-200 p-6 space-y-4"
      >
        {saved && (
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 font-semibold flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4" /> Academic profile saved!
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {[
            ["name", "Student Name", "e.g. Ramya S"],
            ["university", "University", "e.g. Anna University"],
            ["college", "College", "e.g. College of Engineering"],
            ["department", "Department", "e.g. Computer Science"],
            ["course", "Course / Degree", "e.g. B.E. CSE"],
            ["regulation", "Regulation", "e.g. R2021"],
            ["semester", "Semester", "e.g. 5"],
            ["academic_year", "Academic Year", "e.g. 2026-2027"],
          ].map(([key, label, placeholder]) => (
            <div key={key}>
              <label className="block text-xs font-semibold text-slate-700 mb-1">{label}</label>
              <input
                type="text"
                value={form[key as keyof typeof form]}
                onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                placeholder={placeholder}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:border-emerald-500"
              />
            </div>
          ))}
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">
            Default Study Language
          </label>
          <select
            value={form.preferred_language}
            onChange={(e) => setForm({ ...form, preferred_language: e.target.value })}
            className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-sm bg-white"
          >
            <option value="auto">Auto-detect from my question (Recommended)</option>
            <option value="English">English</option>
            <option value="Tanglish">Tanglish</option>
            <option value="Tamil">Tamil</option>
            <option value="Hindi">Hindi</option>
            <option value="Malayalam">Malayalam</option>
            <option value="Telugu">Telugu</option>
          </select>
        </div>

        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 disabled:opacity-50"
        >
          {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
          Save Profile
        </button>
      </form>
    </div>
  );
}
