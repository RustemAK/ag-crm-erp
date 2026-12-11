"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { MOVEMENT_TYPE_LABELS, labelOf } from "@/lib/labels";

interface Nomenclature {
  id: string;
  name: string;
  base_unit: string;
}

interface Brigade {
  id: string;
  name: string;
}

interface Movement {
  id: string;
  movement_type: string;
  nomenclature_id: string;
  qty_base: string;
  brigade_id: string | null;
  comment: string | null;
  created_at: string;
}

export default function WarehouseMovementsPage() {
  const { t, hasPermission } = useAuth();
  const [movements, setMovements] = useState<Movement[]>([]);
  const [noms, setNoms] = useState<Nomenclature[]>([]);
  const [brigades, setBrigades] = useState<Brigade[]>([]);
  const [mode, setMode] = useState<"ISSUE" | "WRITEOFF">("ISSUE");
  const [nomId, setNomId] = useState("");
  const [brigadeId, setBrigadeId] = useState("");
  const [qtyBase, setQtyBase] = useState("100");
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [mvs, n, brs] = await Promise.all([
        apiFetch<Movement[]>("/warehouse/movements"),
        apiFetch<Nomenclature[]>("/warehouse/nomenclature"),
        apiFetch<Brigade[]>("/hr/brigades").catch(() => []),
      ]);
      setMovements(mvs);
      setNoms(n);
      setBrigades(brs);
      if (n.length > 0) setNomId((prev) => prev || n[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки движений ТМЦ");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      if (mode === "ISSUE") {
        await apiFetch("/warehouse/movements/issue", {
          method: "POST",
          body: JSON.stringify({
            nomenclature_id: nomId,
            qty_base: qtyBase,
            brigade_id: brigadeId || null,
            comment: comment || null,
          }),
        });
      } else {
        await apiFetch("/warehouse/movements/write-off", {
          method: "POST",
          body: JSON.stringify({
            nomenclature_id: nomId,
            qty_base: qtyBase,
            movement_type: "WRITE_OFF_TREATMENT",
            comment: comment || null,
          }),
        });
      }
      setComment("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка проведения операции");
    }
  }

  const nomMap = new Map(noms.map((n) => [n.id, n]));
  const brigadeMap = new Map(brigades.map((b) => [b.id, b.name]));

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.movements}</h1>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {hasPermission("warehouse.write") && (
          <form
            onSubmit={handleSubmit}
            className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 md:grid-cols-5 gap-3"
          >
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "ISSUE" | "WRITEOFF")}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="ISSUE">Выдача бригаде (FEFO)</option>
              <option value="WRITEOFF">Списание по обработке (FEFO)</option>
            </select>
            <select
              required
              value={nomId}
              onChange={(e) => setNomId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {noms.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name} ({n.base_unit})
                </option>
              ))}
            </select>
            {mode === "ISSUE" ? (
              <select
                value={brigadeId}
                onChange={(e) => setBrigadeId(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="">Выберите бригаду</option>
                {brigades.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            ) : (
              <input
                placeholder="Комментарий"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            )}
            <input
              type="number"
              min={0.01}
              step="0.01"
              required
              placeholder="Кол-во (баз. ед.)"
              value={qtyBase}
              onChange={(e) => setQtyBase(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              Провести
            </button>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Дата</th>
                <th className="px-4 py-3">Операция</th>
                <th className="px-4 py-3">Номенклатура</th>
                <th className="px-4 py-3">Количество</th>
                <th className="px-4 py-3">Бригада / Комментарий</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {movements.map((m) => {
                const nom = nomMap.get(m.nomenclature_id);
                const qty = Number(m.qty_base);
                return (
                  <tr key={m.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {new Date(m.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-xs font-medium text-slate-700">
                      {labelOf(MOVEMENT_TYPE_LABELS, m.movement_type)}
                    </td>
                    <td className="px-4 py-3 font-medium">{nom?.name || m.nomenclature_id}</td>
                    <td className="px-4 py-3 font-mono text-xs flex items-center gap-1">
                      {qty >= 0 ? (
                        <ArrowDownRight className="w-3.5 h-3.5 text-emerald-600" />
                      ) : (
                        <ArrowUpRight className="w-3.5 h-3.5 text-amber-600" />
                      )}
                      <span>
                        {m.qty_base} {nom?.base_unit || ""}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {m.brigade_id ? brigadeMap.get(m.brigade_id) || m.brigade_id : m.comment || "—"}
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
