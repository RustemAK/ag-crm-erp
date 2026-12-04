"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { DocumentDetailModal } from "@/components/DocumentDetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { DOC_STATUS_LABELS, labelOf } from "@/lib/labels";

interface DocItem {
  id: string;
  doc_number: string;
  title: string;
  status: string;
  amount_kzt: string | null;
  valid_until: string | null;
}

interface CounterpartyOption {
  id: string;
  name: string;
  bin_iin: string;
}

export default function ContractsPage() {
  const { t } = useAuth();
  const [docs, setDocs] = useState<DocItem[]>([]);
  const [counterparties, setCounterparties] = useState<CounterpartyOption[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [docsRes, cpRes] = await Promise.all([
        apiFetch<{ items: DocItem[] }>("/documents?doc_type=CONTRACT&limit=100"),
        apiFetch<{ items: CounterpartyOption[] }>("/counterparties?limit=200").catch(() => ({
          items: [],
        })),
      ]);
      setDocs(docsRes.items);
      setCounterparties(cpRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.contracts}</h1>
        {error && <div className="text-sm text-red-600">{error}</div>}
        <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Номер</th>
                <th className="px-4 py-3">Название</th>
                <th className="px-4 py-3">Сумма</th>
                <th className="px-4 py-3">Действует до</th>
                <th className="px-4 py-3">Статус</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {docs.map((d) => (
                <tr
                  key={d.id}
                  onClick={() => setSelectedDocId(d.id)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-mono text-xs">{d.doc_number}</td>
                  <td className="px-4 py-3 font-medium">{d.title}</td>
                  <td className="px-4 py-3 text-xs">{d.amount_kzt ? `${Number(d.amount_kzt).toLocaleString()} ₸` : "—"}</td>
                  <td className="px-4 py-3 font-mono text-xs">{d.valid_until || "—"}</td>
                  <td className="px-4 py-3 text-xs">{labelOf(DOC_STATUS_LABELS, d.status)}</td>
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
