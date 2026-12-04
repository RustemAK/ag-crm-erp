"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { PURCHASE_STATUS_LABELS, PURCHASE_TRIGGER_LABELS, labelOf } from "@/lib/labels";

interface PurchaseRequest {
  id: string;
  request_number: string;
  status: string;
  trigger_type: string;
  justification: string | null;
  total_budget_kzt: string;
}

export default function WarehousePurchasesPage() {
  const { t, hasPermission } = useAuth();
  const [items, setItems] = useState<PurchaseRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await apiFetch<PurchaseRequest[]>("/purchase-requests"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки заявок");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.purchases}</h1>
        {error && <div className="text-sm text-red-600">{error}</div>}
        <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Номер</th>
                <th className="px-4 py-3">Триггер</th>
                <th className="px-4 py-3">Обоснование</th>
                <th className="px-4 py-3">Статус</th>
                <th className="px-4 py-3">Действие</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {items.map((pr) => (
                <tr key={pr.id}>
                  <td className="px-4 py-3 font-mono text-xs">{pr.request_number}</td>
                  <td className="px-4 py-3 text-xs">{labelOf(PURCHASE_TRIGGER_LABELS, pr.trigger_type)}</td>
                  <td className="px-4 py-3 text-xs text-slate-600">{pr.justification || "—"}</td>
                  <td className="px-4 py-3 text-xs font-medium">
                    {labelOf(PURCHASE_STATUS_LABELS, pr.status)}
                  </td>
                  <td className="px-4 py-3">
                    {pr.status === "ON_APPROVAL" && hasPermission("warehouse.purchase.approve") && (
                      <button
                        type="button"
                        onClick={async () => {
                          await apiFetch(`/purchase-requests/${pr.id}/approve`, { method: "POST" });
                          await load();
                        }}
                        className="inline-flex items-center gap-1 rounded bg-emerald-50 text-emerald-700 px-2.5 py-1 text-xs font-medium"
                      >
                        <Check className="w-3 h-3" /> Утвердить
                      </button>
                    )}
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
