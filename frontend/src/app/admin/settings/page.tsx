"use client";

import React, { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export default function AdminSettingsPage() {
  const { user, lang, switchLang, t } = useAuth();
  const [tgCode, setTgCode] = useState<string | null>(null);

  async function generateTelegramCode() {
    const resp = await apiFetch<{ code: string; expires_in_seconds: number }>(
      "/auth/telegram-link",
      { method: "POST" }
    );
    setTgCode(resp.code);
  }

  return (
    <AppShell>
      <div className="max-w-2xl space-y-6">
        <h1 className="text-2xl font-bold text-slate-900">{t.settingsPage.title}</h1>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <div className="text-sm font-semibold text-slate-800">
            {t.settingsPage.language}
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => switchLang("ru")}
              className={`px-4 py-2 rounded-lg text-sm font-medium ${
                lang === "ru"
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-100 text-slate-700"
              }`}
            >
              Русский (RU)
            </button>
            <button
              type="button"
              onClick={() => switchLang("kk")}
              className={`px-4 py-2 rounded-lg text-sm font-medium ${
                lang === "kk"
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-100 text-slate-700"
              }`}
            >
              Қазақша (KZ)
            </button>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
          <div className="text-sm font-semibold text-slate-800">
            {t.settingsPage.telegram}
          </div>
          <div className="text-sm text-slate-600">
            {user?.telegram_linked
              ? `${t.settingsPage.linked}: @${user.telegram_username || "user"}`
              : t.settingsPage.notLinked}
          </div>
          <button
            type="button"
            onClick={generateTelegramCode}
            className="rounded-lg bg-slate-900 hover:bg-slate-800 text-white px-4 py-2 text-sm font-medium"
          >
            {t.settingsPage.generateCode}
          </button>
          {tgCode && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-sm font-mono text-emerald-900">
              /start {tgCode}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
