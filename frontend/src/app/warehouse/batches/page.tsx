"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { EXPIRY_STATUS_LABELS, labelOf } from "@/lib/labels";

interface Nomenclature {
  id: string;
  sku: string;
  name: string;
  base_unit: string;
  pack_unit: string;
  pack_to_base_ratio: string;
}

interface Batch {
  id: string;
  nomenclature_id: string;
  batch_number: string;
  expiry_date: string | null;
  current_qty_base: string;
  expiry_status: string;
}

const BADGE_CLASS: Record<string, string> = {
  OK: "bg-emerald-50 text-emerald-700",
  WARNING_60D: "bg-amber-50 text-amber-700",
  CRITICAL_30D: "bg-orange-100 text-orange-800",
  EXPIRED: "bg-red-100 text-red-700",
};

export default function WarehouseBatchesPage() {
  const { t, hasPermission } = useAuth();
  const [noms, setNoms] = useState<Nomenclature[]>([]);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [showReceive, setShowReceive] = useState(false);
  const [nomId, setNomId] = useState("");
  const [batchNum, setBatchNum] = useState("");
  const [expiry, setExpiry] = useState("");
  const [packQty, setPackQty] = useState("1");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [n, b] = await Promise.all([
        apiFetch<Nomenclature[]>("/warehouse/nomenclature"),
        apiFetch<Batch[]>("/warehouse/batches"),
      ]);
      setNoms(n);
      setBatches(b);
      if (n.length > 0) setNomId((prev) => prev || n[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки склада");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleReceive(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch("/warehouse/batches", {
        method: "POST",
        body: JSON.stringify({
          nomenclature_id: nomId,
          batch_number: batchNum,
          expiry_date: expiry || null,
          pack_qty: packQty,
        }),
      });
      setShowReceive(false);
      setBatchNum("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка прихода партии");
    }
  }

  const nomMap = new Map(noms.map((n) => [n.id, n]));

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.batches}</h1>
          {hasPermission("warehouse.write") && (
            <button
              type="button"
              onClick={() => setShowReceive((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Приход партии
            </button>
          )}
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {showReceive && (
          <form
            onSubmit={handleReceive}
            className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 md:grid-cols-5 gap-3"
          >
            <select
              value={nomId}
              onChange={(e) => setNomId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {noms.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name}
                </option>
              ))}
            </select>
            <input
              required
              placeholder="Номер партии"
              value={batchNum}
              onChange={(e) => setBatchNum(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="date"
              value={expiry}
              onChange={(e) => setExpiry(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="number"
              min={1}
              placeholder="Кол-во тары"
              value={packQty}
              onChange={(e) => setPackQty(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
            >
              Принять
            </button>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Номенклатура</th>
                <th className="px-4 py-3">Партия</th>
                <th className="px-4 py-3">Остаток</th>
                <th className="px-4 py-3">Срок годности</th>
                <th className="px-4 py-3">Светофор</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {batches.map((b) => {
                const nom = nomMap.get(b.nomenclature_id);
                return (
                  <tr key={b.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {nom?.name || b.nomenclature_id}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{b.batch_number}</td>
                    <td className="px-4 py-3 font-mono text-xs">
                      {b.current_qty_base} {nom?.base_unit || ""}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{b.expiry_date || "—"}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${
                          BADGE_CLASS[b.expiry_status] || "bg-slate-100"
                        }`}
                      >
                        {labelOf(EXPIRY_STATUS_LABELS, b.expiry_status)}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
