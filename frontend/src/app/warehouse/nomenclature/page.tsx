"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface Nomenclature {
  id: string;
  sku: string;
  name: string;
  category: string;
  base_unit: string;
  pack_unit: string;
  pack_to_base_ratio: string;
  min_stock_base: string;
}

export default function NomenclaturePage() {
  const { t, hasPermission } = useAuth();
  const [items, setItems] = useState<Nomenclature[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [category, setCategory] = useState("DISINFECTANT");
  const [baseUnit, setBaseUnit] = useState("мл");
  const [packUnit, setPackUnit] = useState("канистра");
  const [ratio, setRatio] = useState("5000");
  const [minStock, setMinStock] = useState("5000");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await apiFetch<Nomenclature[]>("/warehouse/nomenclature"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch("/warehouse/nomenclature", {
        method: "POST",
        body: JSON.stringify({
          sku,
          name,
          category,
          base_unit: baseUnit,
          pack_unit: packUnit,
          pack_to_base_ratio: ratio,
          min_stock_base: minStock,
        }),
      });
      setShowCreate(false);
      setSku("");
      setName("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.nomenclature}</h1>
          {hasPermission("warehouse.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Добавить номенклатуру
            </button>
          )}
        </div>
        {error && <div className="text-sm text-red-600">{error}</div>}
        {showCreate && (
          <form
            onSubmit={handleCreate}
            className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-4 gap-3"
          >
            <input required placeholder="SKU" value={sku} onChange={(e) => setSku(e.target.value)} className="rounded-lg border px-3 py-2 text-sm" />
            <input required placeholder="Наименование" value={name} onChange={(e) => setName(e.target.value)} className="rounded-lg border px-3 py-2 text-sm" />
            <select value={category} onChange={(e) => setCategory(e.target.value)} className="rounded-lg border px-3 py-2 text-sm">
              <option value="DISINFECTANT">Дезинфектант</option>
              <option value="RODENTICIDE">Родентицид</option>
              <option value="INSECTICIDE">Инсектицид</option>
              <option value="PPE">СИЗ</option>
              <option value="EQUIPMENT">Оборудование</option>
            </select>
            <input placeholder="Базовая ед. (мл/г/шт)" value={baseUnit} onChange={(e) => setBaseUnit(e.target.value)} className="rounded-lg border px-3 py-2 text-sm" />
            <input placeholder="Тара (канистра)" value={packUnit} onChange={(e) => setPackUnit(e.target.value)} className="rounded-lg border px-3 py-2 text-sm" />
            <input type="number" placeholder="Коэф. тары" value={ratio} onChange={(e) => setRatio(e.target.value)} className="rounded-lg border px-3 py-2 text-sm" />
            <input type="number" placeholder="Мин. остаток" value={minStock} onChange={(e) => setMinStock(e.target.value)} className="rounded-lg border px-3 py-2 text-sm" />
            <button type="submit" className="rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium">Сохранить</button>
          </form>
        )}
        <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">SKU</th>
                <th className="px-4 py-3">Наименование</th>
                <th className="px-4 py-3">Фасовка</th>
                <th className="px-4 py-3">Мин. остаток</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {items.map((n) => (
                <tr key={n.id}>
                  <td className="px-4 py-3 font-mono text-xs">{n.sku}</td>
                  <td className="px-4 py-3 font-medium">{n.name}</td>
                  <td className="px-4 py-3 text-xs">1 {n.pack_unit} = {n.pack_to_base_ratio} {n.base_unit}</td>
                  <td className="px-4 py-3 font-mono text-xs">{n.min_stock_base} {n.base_unit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
