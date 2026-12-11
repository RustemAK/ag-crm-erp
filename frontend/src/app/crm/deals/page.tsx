"use client";

import React, { useCallback, useEffect, useState } from "react";
import { GripVertical, Plus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DealDetailModal } from "@/components/DealDetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

const STAGES: { code: string; label: string }[] = [
  { code: "NEW", label: "Новые заявки" },
  { code: "CALCULATION_KP", label: "Расчет / КП" },
  { code: "CONTRACT_REVIEW", label: "Договор и ЭЦП" },
  { code: "IN_PROGRESS", label: "В работе" },
  { code: "COMPLETED_AVR", label: "АВР / Закрытие" },
  { code: "ARCHIVED", label: "Архив" },
  { code: "LOST", label: "Отказ" },
];

interface Deal {
  id: string;
  deal_number: string;
  title: string;
  counterparty_id: string;
  stage: string;
  budget_kzt: string;
}

interface CounterpartyOption {
  id: string;
  name: string;
}

export default function DealsKanbanPage() {
  const { t, hasPermission } = useAuth();
  const canWrite = hasPermission("crm.deals.write");
  const [selectedDealId, setSelectedDealId] = useState<string | null>(null);
  const [draggingDealId, setDraggingDealId] = useState<string | null>(null);
  const [dragOverStage, setDragOverStage] = useState<string | null>(null);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [counterparties, setCounterparties] = useState<CounterpartyOption[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [cpId, setCpId] = useState("");
  const [budget, setBudget] = useState("0");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [dealsRes, cpRes] = await Promise.all([
        apiFetch<Deal[]>("/deals"),
        apiFetch<{ items: CounterpartyOption[] }>("/counterparties?limit=200"),
      ]);
      setDeals(dealsRes);
      setCounterparties(cpRes.items);
      if (cpRes.items.length > 0) setCpId((prev) => prev || cpRes.items[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки сделок");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/deals", {
        method: "POST",
        body: JSON.stringify({
          title,
          counterparty_id: cpId,
          budget_kzt: budget || "0",
        }),
      });
      setTitle("");
      setBudget("0");
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания сделки");
    }
  }

  async function moveStage(dealId: string, toStage: string) {
    setError(null);
    const previousDeals = deals;
    try {
      const body: Record<string, string> = { to_stage: toStage };
      if (toStage === "LOST") {
        const reason = window.prompt("Причина отказа:");
        if (!reason) return;
        body.loss_reason = reason;
      } else {
        setDeals((prev) =>
          prev.map((d) => (d.id === dealId ? { ...d, stage: toStage } : d))
        );
      }
      await apiFetch(`/deals/${dealId}/move-stage`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      await load();
    } catch (err) {
      setDeals(previousDeals);
      setError(err instanceof ApiError ? err.message : "Ошибка смены этапа");
    }
  }

  function handleColumnDragOver(e: React.DragEvent<HTMLDivElement>, stageCode: string) {
    if (!canWrite) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (dragOverStage !== stageCode) {
      setDragOverStage(stageCode);
    }
  }

  function handleColumnDragLeave(e: React.DragEvent<HTMLDivElement>, stageCode: string) {
    if (e.relatedTarget instanceof Node && e.currentTarget.contains(e.relatedTarget)) {
      return;
    }
    setDragOverStage((prev) => (prev === stageCode ? null : prev));
  }

  async function handleColumnDrop(e: React.DragEvent<HTMLDivElement>, stageCode: string) {
    e.preventDefault();
    const droppedId = e.dataTransfer.getData("text/plain") || draggingDealId;
    setDraggingDealId(null);
    setDragOverStage(null);
    if (!canWrite || !droppedId) return;
    const deal = deals.find((item) => item.id === droppedId);
    if (!deal || deal.stage === stageCode) return;
    await moveStage(droppedId, stageCode);
  }

  const cpMap = new Map(counterparties.map((c) => [c.id, c.name]));

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.deals}</h1>
          {hasPermission("crm.deals.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>Новая сделка</span>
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
            className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 md:grid-cols-4 gap-3"
          >
            <input
              required
              placeholder="Название сделки"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              required
              value={cpId}
              onChange={(e) => setCpId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Выберите контрагента</option>
              {counterparties.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <input
              type="number"
              min={0}
              placeholder="Бюджет (KZT)"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              Создать
            </button>
          </form>
        )}

        <div className="flex gap-4 overflow-x-auto pb-4">
          {STAGES.map((stage) => {
            const stageDeals = deals.filter((d) => d.stage === stage.code);
            const isDropTarget = dragOverStage === stage.code && draggingDealId !== null;
            return (
              <div
                key={stage.code}
                data-stage={stage.code}
                onDragOver={(e) => handleColumnDragOver(e, stage.code)}
                onDragLeave={(e) => handleColumnDragLeave(e, stage.code)}
                onDrop={(e) => handleColumnDrop(e, stage.code)}
                className={`w-72 shrink-0 rounded-xl p-3 border min-h-[260px] transition-all ${
                  isDropTarget
                    ? "bg-emerald-50/80 border-emerald-400 ring-2 ring-emerald-500/60"
                    : "bg-slate-100 border-slate-200"
                }`}
              >
                <div className="flex items-center justify-between mb-3 px-1">
                  <span className="text-xs font-semibold uppercase text-slate-700">
                    {stage.label}
                  </span>
                  <span className="text-xs bg-white px-2 py-0.5 rounded-full text-slate-600 font-medium">
                    {stageDeals.length}
                  </span>
                </div>
                <div className="space-y-2.5">
                  {stageDeals.map((d) => (
                    <div
                      key={d.id}
                      draggable={canWrite}
                      onDragStart={(e) => {
                        if (!canWrite) return;
                        e.dataTransfer.setData("text/plain", d.id);
                        e.dataTransfer.effectAllowed = "move";
                        setDraggingDealId(d.id);
                      }}
                      onDragEnd={() => {
                        setDraggingDealId(null);
                        setDragOverStage(null);
                      }}
                      onClick={() => setSelectedDealId(d.id)}
                      className={`bg-white rounded-lg p-3 border border-slate-200 shadow-sm space-y-2 cursor-pointer hover:border-emerald-400 hover:shadow transition-all ${
                        draggingDealId === d.id ? "opacity-50 ring-2 ring-emerald-400" : ""
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="text-[11px] font-mono text-slate-400">{d.deal_number}</span>
                        {canWrite && (
                          <GripVertical className="w-3.5 h-3.5 text-slate-300 cursor-grab shrink-0" />
                        )}
                      </div>
                      <div className="text-sm font-medium text-slate-900">{d.title}</div>
                      {cpMap.get(d.counterparty_id) && (
                        <div className="text-[11px] text-slate-500 truncate">
                          {cpMap.get(d.counterparty_id)}
                        </div>
                      )}
                      <div className="text-xs font-semibold text-emerald-700">
                        {Number(d.budget_kzt).toLocaleString("ru-RU")} ₸
                      </div>
                      {canWrite && (
                        <select
                          value={d.stage}
                          onClick={(e) => e.stopPropagation()}
                          onChange={(e) => moveStage(d.id, e.target.value)}
                          className="w-full rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs"
                        >
                          {STAGES.map((s) => (
                            <option key={s.code} value={s.code}>
                              {s.label}
                            </option>
                          ))}
                        </select>
                      )}
                    </div>
                  ))}
                  {stageDeals.length === 0 && (
                    <div className="rounded-lg border border-dashed border-slate-300/80 py-8 text-center text-[11px] text-slate-400">
                      {isDropTarget ? "Отпустите карточку здесь" : "Перетащите сделку сюда"}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        <DealDetailModal
          dealId={selectedDealId}
          onClose={() => setSelectedDealId(null)}
          onChanged={load}
          stages={STAGES}
          counterparties={counterparties}
        />
      </div>
    </AppShell>
  );
}
