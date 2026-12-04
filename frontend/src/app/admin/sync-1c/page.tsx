"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface SyncLogItem {
  id: number;
  started_at: string;
  direction: string;
  entity_type: string;
  records_total: number;
  records_success: number;
  records_failed: number;
  status: string;
}

export default function Sync1CPage() {
  const { t } = useAuth();
  const [logs, setLogs] = useState<SyncLogItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<SyncLogItem[]>("/integrations/1c/sync-logs")
      .then(setLogs)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Ошибка загрузки логов"));
  }, []);

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.sync1c}</h1>
        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Время</th>
                <th className="px-4 py-3">Направление</th>
                <th className="px-4 py-3">Сущность</th>
                <th className="px-4 py-3">Всего / Успешно / Ошибок</th>
                <th className="px-4 py-3">Статус</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {logs.map((l) => (
                <tr key={l.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {new Date(l.started_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{l.direction}</td>
                  <td className="px-4 py-3 text-xs">{l.entity_type}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {l.records_total} / {l.records_success} / {l.records_failed}
                  </td>
                  <td className="px-4 py-3 text-xs font-medium">{l.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
