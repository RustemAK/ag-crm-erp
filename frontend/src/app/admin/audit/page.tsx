"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface AuditItem {
  id: number;
  occurred_at: string;
  user_id: string | null;
  actor_type: string;
  action: string;
  entity_type: string;
  entity_id: string;
  ip_address: string | null;
  details_json: Record<string, unknown>;
}

export default function AdminAuditPage() {
  const { t } = useAuth();
  const [items, setItems] = useState<AuditItem[]>([]);
  const [total, setTotal] = useState(0);
  const [actionFilter, setActionFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadLogs = useCallback(async () => {
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "50", offset: "0" });
      if (actionFilter) qs.set("action", actionFilter);
      const data = await apiFetch<{ items: AuditItem[]; total: number }>(
        `/audit-logs?${qs.toString()}`
      );
      setItems(data.items);
      setTotal(data.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки журнала");
    }
  }, [actionFilter]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">{t.auditPage.title}</h1>
            <p className="text-xs text-slate-500 mt-1">Всего записей: {total}</p>
          </div>
          <select
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">{t.auditPage.allActions}</option>
            <option value="LOGIN">LOGIN</option>
            <option value="LOGIN_FAILED">LOGIN_FAILED</option>
            <option value="LOGOUT">LOGOUT</option>
            <option value="USER_CREATE">USER_CREATE</option>
            <option value="USER_UPDATE">USER_UPDATE</option>
          </select>
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">{t.auditPage.time}</th>
                <th className="px-4 py-3">{t.auditPage.action}</th>
                <th className="px-4 py-3">{t.auditPage.entity}</th>
                <th className="px-4 py-3">{t.auditPage.actor}</th>
                <th className="px-4 py-3">{t.auditPage.ip}</th>
                <th className="px-4 py-3">{t.auditPage.details}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 text-xs text-slate-500 whitespace-nowrap">
                    {new Date(row.occurred_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs font-semibold text-slate-800">
                    {row.action}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-slate-600">
                    {row.entity_type}:{row.entity_id.slice(0, 8)}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-slate-600">{row.actor_type}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-500">
                    {row.ip_address || "—"}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-500 max-w-xs truncate">
                    {JSON.stringify(row.details_json)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
