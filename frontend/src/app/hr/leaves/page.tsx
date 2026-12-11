"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { LEAVE_TYPE_LABELS, labelOf } from "@/lib/labels";

interface EmployeeOption {
  id: string;
  full_name: string;
}

interface LeaveItem {
  id: string;
  employee_id: string;
  leave_type: string;
  start_date: string;
  end_date: string;
  order_doc_id: string | null;
}

export default function HrLeavesPage() {
  const { t, hasPermission } = useAuth();
  const [leaves, setLeaves] = useState<LeaveItem[]>([]);
  const [employees, setEmployees] = useState<EmployeeOption[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [empId, setEmpId] = useState("");
  const [leaveType, setLeaveType] = useState("VACATION");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [lv, emps] = await Promise.all([
        apiFetch<LeaveItem[]>("/hr/leaves"),
        apiFetch<EmployeeOption[]>("/hr/employees"),
      ]);
      setLeaves(lv);
      setEmployees(emps);
      if (emps.length > 0) setEmpId((prev) => prev || emps[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки отпусков");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/hr/leaves", {
        method: "POST",
        body: JSON.stringify({
          employee_id: empId,
          leave_type: leaveType,
          start_date: startDate,
          end_date: endDate,
        }),
      });
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка оформления отпуска");
    }
  }

  const empMap = new Map(employees.map((e) => [e.id, e.full_name]));

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.leaves}</h1>
          {hasPermission("hr.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Оформить отпуск / командировку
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
              required
              value={empId}
              onChange={(e) => setEmpId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Сотрудник</option>
              {employees.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.full_name}
                </option>
              ))}
            </select>
            <select
              value={leaveType}
              onChange={(e) => setLeaveType(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="VACATION">Отпуск</option>
              <option value="SICK_LEAVE">Больничный</option>
              <option value="BUSINESS_TRIP">Командировка</option>
              <option value="UNPAID">Без сохранения ЗП</option>
            </select>
            <input
              type="date"
              required
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="date"
              required
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
            >
              Сохранить
            </button>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Сотрудник</th>
                <th className="px-4 py-3">Тип</th>
                <th className="px-4 py-3">С</th>
                <th className="px-4 py-3">По</th>
                <th className="px-4 py-3">Приказ ЭЦП</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {leaves.map((l) => (
                <tr key={l.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900">
                    {empMap.get(l.employee_id) || l.employee_id}
                  </td>
                  <td className="px-4 py-3 text-xs">{labelOf(LEAVE_TYPE_LABELS, l.leave_type)}</td>
                  <td className="px-4 py-3 font-mono text-xs">{l.start_date}</td>
                  <td className="px-4 py-3 font-mono text-xs">{l.end_date}</td>
                  <td className="px-4 py-3 font-mono text-xs">{l.order_doc_id || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
