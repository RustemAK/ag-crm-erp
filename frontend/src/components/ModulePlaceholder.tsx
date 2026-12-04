"use client";

import React from "react";
import { AppShell } from "./AppShell";
import { useAuth } from "@/lib/auth-context";

export function ModulePlaceholder({
  title,
  stageLabel,
}: {
  title: string;
  stageLabel: string;
}) {
  const { t } = useAuth();
  return (
    <AppShell>
      <div className="max-w-3xl bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
        <div className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 mb-3">
          {t.stagePlaceholder.badge} — {stageLabel}
        </div>
        <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
        <p className="mt-2 text-sm text-slate-600">{t.stagePlaceholder.description}</p>
      </div>
    </AppShell>
  );
}
