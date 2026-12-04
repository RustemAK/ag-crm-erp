"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Download, Search, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DocumentDetailModal } from "@/components/DocumentDetailModal";
import { apiFetch, apiFetchBlob, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { DOC_STATUS_LABELS, DOC_TYPE_LABELS, labelOf } from "@/lib/labels";

interface ArchiveDoc {
  id: string;
  doc_number: string;
  doc_type: string;
  title: string;
  status: string;
  valid_until: string | null;
  verify_hash: string | null;
}

interface CounterpartyOption {
  id: string;
  name: string;
  bin_iin: string;
}

export default function ArchivePage() {
  const { t, hasPermission } = useAuth();
  const [items, setItems] = useState<ArchiveDoc[]>([]);
  const [counterparties, setCounterparties] = useState<CounterpartyOption[]>([]);
  const [q, setQ] = useState("");
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const qs = new URLSearchParams({ limit: "100" });
      if (q.trim()) qs.set("q", q.trim());
      const [res, cpRes] = await Promise.all([
        apiFetch<{ items: ArchiveDoc[] }>(`/archive?${qs.toString()}`),
        apiFetch<{ items: CounterpartyOption[] }>("/counterparties?limit=200").catch(() => ({
          items: [],
        })),
      ]);
      setItems(res.items);
      setCounterparties(cpRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки архива");
    }
  }, [q]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSoftDelete(id: string) {
    const reason = window.prompt("Причина мягкого удаления (обязательно для аудита):");
    if (!reason || reason.trim().length < 3) return;
    try {
      await apiFetch(`/archive/${id}`, {
        method: "DELETE",
        body: JSON.stringify({ reason }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка удаления");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.archive}</h1>

        <div className="relative max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Поиск по номеру или названию..."
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
          />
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
                <th className="px-4 py-3">Номер</th>
                <th className="px-4 py-3">Тип</th>
                <th className="px-4 py-3">Название</th>
                <th className="px-4 py-3">Статус</th>
                <th className="px-4 py-3">Действует до</th>
                <th className="px-4 py-3">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((d) => (
                <tr
                  key={d.id}
                  onClick={() => setSelectedDocId(d.id)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-mono text-xs">{d.doc_number}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {labelOf(DOC_TYPE_LABELS, d.doc_type)}
                  </td>
                  <td className="px-4 py-3 font-medium text-slate-900">{d.title}</td>
                  <td className="px-4 py-3 text-xs">{labelOf(DOC_STATUS_LABELS, d.status)}</td>
                  <td className="px-4 py-3 text-xs font-mono">{d.valid_until || "—"}</td>
                  <td
                    className="px-4 py-3 flex items-center gap-3"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <button
                      type="button"
                      onClick={async () => {
                        setError(null);
                        try {
                          const blob = await apiFetchBlob(`/documents/${d.id}/download?stamped=true`);
                          const url = URL.createObjectURL(blob);
                          window.open(url, "_blank", "noopener,noreferrer");
                          setTimeout(() => URL.revokeObjectURL(url), 60000);
                        } catch (err) {
                          setError(err instanceof ApiError ? err.message : "Ошибка скачивания файла");
                        }
                      }}
                      className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700"
                    >
                      <Download className="w-3.5 h-3.5" /> PDF
                    </button>
                    {hasPermission("archive.soft_delete") && (
                      <button
                        type="button"
                        onClick={() => handleSoftDelete(d.id)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-red-600"
                      >
                        <Trash2 className="w-3.5 h-3.5" /> Удалить
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <DocumentDetailModal
          documentId={selectedDocId}
          onClose={() => setSelectedDocId(null)}
          onChanged={load}
          counterparties={counterparties}
        />
      </div>
    </AppShell>
  );
}
