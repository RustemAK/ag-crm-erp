"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface Brigade {
  id: string;
  name: string;
  is_active: boolean;
  member_ids: string[];
}

export default function HrBrigadesPage() {
  const { t } = useAuth();
  const [items, setItems] = useState<Brigade[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<Brigade[]>("/hr/brigades")
      .then(setItems)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Ошибка загрузки"));
  }, []);

  return (
    <AppShell>
      <div className="space-y-5">
        <h1 className="text-2xl font-bold text-slate-900">{t.nav.brigades}</h1>
        {error && <div className="text-sm text-red-600">{error}</div>}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {items.map((b) => (
            <div key={b.id} className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
              <div className="font-semibold text-slate-900">{b.name}</div>
              <div className="text-xs text-slate-500 mt-1">
                Участников: {b.member_ids.length}
              </div>
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
