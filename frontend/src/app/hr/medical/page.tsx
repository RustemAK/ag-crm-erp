"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { EXPIRY_STATUS_LABELS, MEDICAL_TYPE_LABELS, labelOf } from "@/lib/labels";

interface MedicalRecord {
  id: string;
  employee_id: string;
  record_type: string;
  document_number: string | null;
  expiry_date: string;
  expiry_status: string;
}

interface EmployeeOption {
  id: string;
  full_name: string;
}

const BADGE_CLASS: Record<string, string> = {
  OK: "bg-emerald-50 text-emerald-700",
  WARNING_60D: "bg-amber-50 text-amber-700",
  CRITICAL_30D: "bg-orange-100 text-orange-800",
  EXPIRED: "bg-red-100 text-red-700",
};

export default function HrMedicalPage() {
  const { t } = useAuth();
  const [rows, setRows] = useState<MedicalRecord[]>([]);
  const [employees, setEmployees] = useState<EmployeeOption[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<MedicalRecord[]>("/hr/medical-records"),
      apiFetch<EmployeeOption[]>("/hr/employees").catch(() => []),
    ])
      .then(([recs, emps]) => {
        setRows(recs);
        setEmployees(emps);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Ошибка загрузки"));
  }, []);

  const empMap = new Map(employees.map((e) => [e.id, e.full_name]));

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.medical}</h1>
        {error && <div className="text-sm text-red-600">{error}</div>}
        <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Сотрудник</th>
                <th className="px-4 py-3">Тип</th>
                <th className="px-4 py-3">Номер</th>
                <th className="px-4 py-3">Срок действия</th>
                <th className="px-4 py-3">Светофор</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-3 font-medium text-slate-900">
                    {empMap.get(r.employee_id) || r.employee_id}
                  </td>
                  <td className="px-4 py-3 text-slate-700">
                    {labelOf(MEDICAL_TYPE_LABELS, r.record_type)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{r.document_number || "—"}</td>
                  <td className="px-4 py-3 font-mono text-xs">{r.expiry_date}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${
                        BADGE_CLASS[r.expiry_status] || "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {labelOf(EXPIRY_STATUS_LABELS, r.expiry_status)}
                    </span>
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
