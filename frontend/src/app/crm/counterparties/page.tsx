"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Plus, Search, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { CounterpartyDetailModal } from "@/components/CounterpartyDetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { COUNTERPARTY_TYPE_LABELS, labelOf } from "@/lib/labels";

interface Counterparty {
  id: string;
  type: string;
  name: string;
  short_name: string | null;
  bin_iin: string;
  phone: string | null;
  email: string | null;
  legal_address: string | null;
}

export default function CounterpartiesPage() {
  const { t, hasPermission } = useAuth();
  const [selectedCpId, setSelectedCpId] = useState<string | null>(null);
  const [items, setItems] = useState<Counterparty[]>([]);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [importInfo, setImportInfo] = useState<string | null>(null);

  const [type, setType] = useState("LEGAL");
  const [name, setName] = useState("");
  const [binIin, setBinIin] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [address, setAddress] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "100" });
      if (q.trim()) qs.set("q", q.trim());
      const res = await apiFetch<{ items: Counterparty[]; total: number }>(
        `/counterparties?${qs.toString()}`
      );
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки контрагентов");
    }
  }, [q]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/counterparties", {
        method: "POST",
        body: JSON.stringify({
          type,
          name,
          bin_iin: binIin,
          phone: phone || null,
          email: email || null,
          legal_address: address || null,
        }),
      });
      setShowCreate(false);
      setName("");
      setBinIin("");
      setPhone("");
      setEmail("");
      setAddress("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания");
    }
  }

  async function handleExcelUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setImportInfo(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await apiFetch<{
        total_rows: number;
        imported_count: number;
        duplicate_count: number;
        invalid_count: number;
      }>("/counterparties/import-excel?dry_run=false", {
        method: "POST",
        body: form,
      });
      setImportInfo(
        `Импортировано: ${res.imported_count}, дублей: ${res.duplicate_count}, ошибок: ${res.invalid_count}`
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка импорта Excel");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">{t.nav.counterparties}</h1>
            <p className="text-xs text-slate-500 mt-0.5">Всего в базе: {total}</p>
          </div>
          {hasPermission("crm.counterparties.write") && (
            <div className="flex items-center gap-2">
              <label className="cursor-pointer inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700">
                <Upload className="w-4 h-4" />
                <span>Импорт Excel</span>
                <input
                  type="file"
                  accept=".xlsx,.xlsm"
                  onChange={handleExcelUpload}
                  className="hidden"
                />
              </label>
              <button
                type="button"
                onClick={() => setShowCreate((v) => !v)}
                className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
              >
                <Plus className="w-4 h-4" />
                <span>Добавить контрагента</span>
              </button>
            </div>
          )}
        </div>

        <div className="relative max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Поиск по названию или БИН/ИИН..."
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
          />
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}
        {importInfo && (
          <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800">
            {importInfo}
          </div>
        )}

        {showCreate && (
          <form
            onSubmit={handleCreate}
            className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm grid grid-cols-1 md:grid-cols-3 gap-4"
          >
            <select
              value={type}
              onChange={(e) => setType(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="LEGAL">ТОО / АО (Юрлицо)</option>
              <option value="IE">ИП</option>
              <option value="INDIVIDUAL">Физлицо</option>
            </select>
            <input
              required
              placeholder="Наименование"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              required
              maxLength={12}
              minLength={12}
              placeholder="БИН / ИИН (12 цифр)"
              value={binIin}
              onChange={(e) => setBinIin(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Телефон"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Юридический адрес"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <div className="md:col-span-3 flex gap-2">
              <button
                type="submit"
                className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
              >
                Сохранить
              </button>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-lg bg-slate-100 px-4 py-2 text-sm text-slate-700"
              >
                Отмена
              </button>
            </div>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Наименование</th>
                <th className="px-4 py-3">Тип</th>
                <th className="px-4 py-3">БИН / ИИН</th>
                <th className="px-4 py-3">Контакты</th>
                <th className="px-4 py-3">Адрес</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((cp) => (
                <tr
                  key={cp.id}
                  onClick={() => setSelectedCpId(cp.id)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-medium text-slate-900 flex items-center gap-2">
                    <Building2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span className="hover:text-emerald-700">{cp.name}</span>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {labelOf(COUNTERPARTY_TYPE_LABELS, cp.type)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">{cp.bin_iin}</td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    <div>{cp.phone || "—"}</div>
                    <div className="text-slate-400">{cp.email || ""}</div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">{cp.legal_address || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <CounterpartyDetailModal
          counterpartyId={selectedCpId}
          onClose={() => setSelectedCpId(null)}
          onChanged={load}
        />
      </div>
    </AppShell>
  );
}
