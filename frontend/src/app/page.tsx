"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface ExecutiveDashboard {
  deals_by_stage: Record<string, number>;
  active_pipeline_budget_kzt: string;
  documents_in_approval: number;
  documents_awaiting_sign: number;
  expiring_contracts_30d: number;
  expiring_contracts_14d: number;
  overdue_tasks_count: number;
  unpaid_invoices_kzt: string;
  overdue_invoices_count: number;
  unread_notifications_count: number;
}

export default function DashboardPage() {
  const { user, t, hasAnyPermission } = useAuth();
  const [kpi, setKpi] = useState<ExecutiveDashboard | null>(null);

  useEffect(() => {
    if (hasAnyPermission(["dashboard.read", "dashboard.read_finance"])) {
      apiFetch<ExecutiveDashboard>("/dashboard/executive")
        .then(setKpi)
        .catch(() => setKpi(null));
    }
  }, [hasAnyPermission]);

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.dashboard}</h1>
          <p className="text-sm text-slate-500 mt-1">
            {user?.full_name} — {user?.roles.join(", ")}
          </p>
        </div>

        {kpi ? (
          <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-4 gap-4">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <div className="text-xs font-medium uppercase text-slate-400">
                {t.dashboardPage.pipelineBudget}
              </div>
              <div className="mt-2 text-2xl font-bold text-emerald-700">
                {Number(kpi.active_pipeline_budget_kzt).toLocaleString()} ₸
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <div className="text-xs font-medium uppercase text-slate-400">
                {t.dashboardPage.approvalAndSign}
              </div>
              <div className="mt-2 text-2xl font-bold text-slate-900">
                {kpi.documents_in_approval} / {kpi.documents_awaiting_sign}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <div className="text-xs font-medium uppercase text-slate-400">
                {t.dashboardPage.expiringContracts}
              </div>
              <div className="mt-2 text-2xl font-bold text-amber-600">
                {kpi.expiring_contracts_30d} / {kpi.expiring_contracts_14d}
              </div>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <div className="text-xs font-medium uppercase text-slate-400">
                {t.dashboardPage.receivables}
              </div>
              <div className="mt-2 text-2xl font-bold text-red-600">
                {Number(kpi.unpaid_invoices_kzt).toLocaleString()} ₸ ({kpi.overdue_invoices_count})
              </div>
            </div>
          </div>
        ) : (
          <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm text-sm text-slate-600">
            {t.dashboardPage.welcome}
          </div>
        )}
      </div>
    </AppShell>
  );
}
