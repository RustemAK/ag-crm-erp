"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Plus, Save } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { SCHEDULE_STATUS_LABELS, labelOf } from "@/lib/labels";

interface ScheduleItem {
  id: string;
  object_id: string;
  brigade_id: string | null;
  planned_date: string;
  completed_at: string | null;
  status: string;
  notes: string | null;
}

interface BrigadeOption {
  id: string;
  name: string;
}

interface ObjectOption {
  id: string;
  name: string;
  address?: string;
}

export default function SchedulesPage() {
  const { t, hasPermission } = useAuth();
  const canWrite = hasPermission("crm.deals.write");
  const [rows, setRows] = useState<ScheduleItem[]>([]);
  const [objects, setObjects] = useState<ObjectOption[]>([]);
  const [brigades, setBrigades] = useState<BrigadeOption[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [objectId, setObjectId] = useState("");
  const [plannedDate, setPlannedDate] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<ScheduleItem | null>(null);
  const [editDate, setEditDate] = useState("");
  const [editBrigadeId, setEditBrigadeId] = useState("");
  const [editStatus, setEditStatus] = useState("PLANNED");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [editMsg, setEditMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [scheds, objs, brigs] = await Promise.all([
        apiFetch<ScheduleItem[]>("/treatments/schedule"),
        apiFetch<ObjectOption[]>("/objects"),
        apiFetch<BrigadeOption[]>("/hr/brigades").catch(() => []),
      ]);
      setRows(scheds);
      setObjects(objs);
      setBrigades(brigs);
      if (!objectId && objs.length > 0) setObjectId(objs[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки графика");
    }
  }, [objectId]);

  function openSchedule(r: ScheduleItem) {
    setSelected(r);
    setEditDate(r.planned_date);
    setEditBrigadeId(r.brigade_id ?? "");
    setEditStatus(r.status);
    setEditNotes(r.notes ?? "");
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
      const updated = await apiFetch<ScheduleItem>(`/treatments/schedule/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          planned_date: editDate,
          brigade_id: editBrigadeId || null,
          status: editStatus,
          notes: editNotes.trim() || null,
        }),
      });
      setSelected(updated);
      setEditMsg("График обработки обновлён");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка сохранения графика");
    } finally {
      setSavingEdit(false);
    }
  }

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/treatments/schedule", {
        method: "POST",
        body: JSON.stringify({
          object_id: objectId,
          planned_date: plannedDate,
          notes: notes || null,
        }),
      });
      setShowCreate(false);
      setNotes("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка планирования");
    }
  }

  async function markCompleted(id: string) {
    try {
      await apiFetch(`/treatments/schedule/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: "COMPLETED" }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка обновления");
    }
  }

  const objMap = new Map(objects.map((o) => [o.id, o.name]));

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.schedules}</h1>
          {hasPermission("crm.deals.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>Запланировать обработку</span>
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
            <select
              required
              value={objectId}
              onChange={(e) => setObjectId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Выберите объект</option>
              {objects.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
            <input
              type="date"
              required
              value={plannedDate}
              onChange={(e) => setPlannedDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Примечание"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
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

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Дата</th>
                <th className="px-4 py-3">Объект</th>
                <th className="px-4 py-3">Статус</th>
                <th className="px-4 py-3">Примечание</th>
                <th className="px-4 py-3">Действие</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr
                  key={r.id}
                  onClick={() => openSchedule(r)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">{r.planned_date}</td>
                  <td className="px-4 py-3 font-medium text-slate-900">
                    {objMap.get(r.object_id) || r.object_id}
                  </td>
                  <td className="px-4 py-3">
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700">
                      {labelOf(SCHEDULE_STATUS_LABELS, r.status)}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">{r.notes || "—"}</td>
                  <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                    {r.status !== "COMPLETED" && canWrite && (
                      <button
                        type="button"
                        onClick={() => markCompleted(r.id)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 hover:text-emerald-800"
                      >
                        <CheckCircle2 className="w-4 h-4" />
                        <span>Выполнено</span>
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <DetailModal
          open={Boolean(selected)}
          onClose={() => setSelected(null)}
          title={selected ? objMap.get(selected.object_id) || "Обработка" : "Обработка"}
          subtitle={
            selected
              ? objects.find((o) => o.id === selected.object_id)?.address ||
                `План: ${selected.planned_date}`
              : undefined
          }
          badge={selected ? labelOf(SCHEDULE_STATUS_LABELS, selected.status) : undefined}
          size="md"
        >
          {selected && (
            <form onSubmit={handleSaveEdit} className="space-y-4">
              {editMsg && (
                <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
                  {editMsg}
                </div>
              )}
              {selected.completed_at && (
                <div className="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-xs text-slate-700">
                  Завершено: {new Date(selected.completed_at).toLocaleString("ru-RU")}
                </div>
              )}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Плановая дата
                  </label>
                  <input
                    type="date"
                    required
                    disabled={!canWrite}
                    value={editDate}
                    onChange={(e) => setEditDate(e.target.value)}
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
                    <option value="PLANNED">Запланировано</option>
                    <option value="IN_PROGRESS">В работе</option>
                    <option value="COMPLETED">Выполнено</option>
                    <option value="RESCHEDULED">Перенесено</option>
                    <option value="CANCELLED">Отменено</option>
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">Бригада</label>
                  <select
                    disabled={!canWrite}
                    value={editBrigadeId}
                    onChange={(e) => setEditBrigadeId(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  >
                    <option value="">Не назначена</option>
                    {brigades.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Примечание
                  </label>
                  <textarea
                    rows={3}
                    disabled={!canWrite}
                    value={editNotes}
                    onChange={(e) => setEditNotes(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
              </div>

              {canWrite && (
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={savingEdit}
                    className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-sm font-medium"
                  >
                    <Save className="w-4 h-4" />
                    <span>Сохранить</span>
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
