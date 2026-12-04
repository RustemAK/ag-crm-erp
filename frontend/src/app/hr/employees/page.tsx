"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Save } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { EMPLOYEE_CATEGORY_LABELS, EMPLOYEE_STATUS_LABELS, labelOf } from "@/lib/labels";

interface Employee {
  id: string;
  employee_category: string;
  full_name: string;
  iin: string;
  phone: string | null;
  position: string;
  hire_date: string;
  dismissal_date?: string | null;
  status: string;
}

export default function HrEmployeesPage() {
  const { t, hasPermission } = useAuth();
  const canWrite = hasPermission("hr.write");
  const [items, setItems] = useState<Employee[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [category, setCategory] = useState("FIELD_WORKER");
  const [fullName, setFullName] = useState("");
  const [iin, setIin] = useState("");
  const [position, setPosition] = useState("Дезинфектор");
  const [hireDate, setHireDate] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<Employee | null>(null);
  const [editPhone, setEditPhone] = useState("");
  const [editPosition, setEditPosition] = useState("");
  const [editStatus, setEditStatus] = useState("ACTIVE");
  const [editDismissalDate, setEditDismissalDate] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [editMsg, setEditMsg] = useState<string | null>(null);

  function openEmployee(emp: Employee) {
    setSelected(emp);
    setEditPhone(emp.phone ?? "");
    setEditPosition(emp.position);
    setEditStatus(emp.status);
    setEditDismissalDate(emp.dismissal_date ?? "");
    setEditMsg(null);
    setError(null);
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !canWrite) return;
    setSavingEdit(true);
    setError(null);
    setEditMsg(null);
    try {
      const updated = await apiFetch<Employee>(`/hr/employees/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          phone: editPhone.trim() || null,
          position: editPosition.trim(),
          status: editStatus,
          dismissal_date: editStatus === "DISMISSED" ? editDismissalDate || null : null,
        }),
      });
      setSelected(updated);
      setEditMsg("Данные сотрудника обновлены");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка обновления сотрудника");
    } finally {
      setSavingEdit(false);
    }
  }

  const load = useCallback(async () => {
    try {
      setItems(await apiFetch<Employee[]>("/hr/employees"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки штата");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch("/hr/employees", {
        method: "POST",
        body: JSON.stringify({
          employee_category: category,
          full_name: fullName,
          iin,
          position,
          hire_date: hireDate,
        }),
      });
      setShowCreate(false);
      setFullName("");
      setIin("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка добавления сотрудника");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.employees}</h1>
          {hasPermission("hr.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Добавить сотрудника
            </button>
          )}
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {showCreate && (
          <form
            onSubmit={handleCreate}
            className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 md:grid-cols-5 gap-3"
          >
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="FIELD_WORKER">Выездной рабочий</option>
              <option value="OFFICE">Офисный сотрудник</option>
            </select>
            <input
              required
              placeholder="ФИО"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              required
              minLength={12}
              maxLength={12}
              placeholder="ИИН (12 цифр)"
              value={iin}
              onChange={(e) => setIin(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              required
              placeholder="Должность"
              value={position}
              onChange={(e) => setPosition(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="date"
              required
              value={hireDate}
              onChange={(e) => setHireDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <div className="md:col-span-5">
              <button
                type="submit"
                className="rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
              >
                Сохранить
              </button>
            </div>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">ФИО</th>
                <th className="px-4 py-3">Категория</th>
                <th className="px-4 py-3">ИИН</th>
                <th className="px-4 py-3">Должность</th>
                <th className="px-4 py-3">Статус</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((e) => (
                <tr
                  key={e.id}
                  onClick={() => openEmployee(e)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-medium text-slate-900">{e.full_name}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {labelOf(EMPLOYEE_CATEGORY_LABELS, e.employee_category)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{e.iin}</td>
                  <td className="px-4 py-3 text-xs text-slate-600">{e.position}</td>
                  <td className="px-4 py-3 text-xs">
                    {labelOf(EMPLOYEE_STATUS_LABELS, e.status)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <DetailModal
          open={Boolean(selected)}
          onClose={() => setSelected(null)}
          title={selected ? selected.full_name : "Карточка сотрудника"}
          subtitle={
            selected ? `ИИН: ${selected.iin} • Приём: ${selected.hire_date}` : undefined
          }
          badge={selected ? labelOf(EMPLOYEE_STATUS_LABELS, selected.status) : undefined}
          size="md"
        >
          {selected && (
            <form onSubmit={handleSaveEdit} className="space-y-4">
              {editMsg && (
                <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
                  {editMsg}
                </div>
              )}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Категория</div>
                  <div className="font-semibold text-slate-900 mt-1">
                    {labelOf(EMPLOYEE_CATEGORY_LABELS, selected.employee_category)}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Дата найма</div>
                  <div className="font-mono font-semibold text-slate-900 mt-1">
                    {selected.hire_date}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Должность
                  </label>
                  <input
                    required
                    disabled={!canWrite}
                    value={editPosition}
                    onChange={(e) => setEditPosition(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Телефон</label>
                  <input
                    disabled={!canWrite}
                    value={editPhone}
                    onChange={(e) => setEditPhone(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Статус</label>
                  <select
                    disabled={!canWrite}
                    value={editStatus}
                    onChange={(e) => setEditStatus(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  >
                    <option value="ACTIVE">Работает (ACTIVE)</option>
                    <option value="ON_LEAVE">В отпуске (ON_LEAVE)</option>
                    <option value="DISMISSED">Уволен (DISMISSED)</option>
                  </select>
                </div>
                {editStatus === "DISMISSED" && (
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">
                      Дата увольнения
                    </label>
                    <input
                      type="date"
                      disabled={!canWrite}
                      value={editDismissalDate}
                      onChange={(e) => setEditDismissalDate(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                    />
                  </div>
                )}
              </div>

              {canWrite && (
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={savingEdit}
                    className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-sm font-medium"
                  >
                    <Save className="w-4 h-4" /> Сохранить
                  </button>
                </div>
              )}
            </form>
          )}
        </DetailModal>
      </div>
    </AppShell>
  );
}
