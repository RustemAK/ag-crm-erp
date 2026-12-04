"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Plus, Save } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { TASK_PRIORITY_LABELS, TASK_STATUS_LABELS, labelOf } from "@/lib/labels";

interface ChecklistItem {
  id: string;
  title: string;
  is_done: boolean;
  sort_order: number;
}

interface TaskItem {
  id: string;
  title: string;
  description?: string | null;
  priority: string;
  status: string;
  due_at: string | null;
  completed_at?: string | null;
  checklist?: ChecklistItem[];
}

export default function TasksPage() {
  const { t, hasPermission } = useAuth();
  const canWrite = hasPermission("tasks.write");
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState("MEDIUM");
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<TaskItem | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editPriority, setEditPriority] = useState("MEDIUM");
  const [editStatus, setEditStatus] = useState("OPEN");
  const [newCheckItem, setNewCheckItem] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const load = useCallback(async () => {
    try {
      const list = await apiFetch<TaskItem[]>("/tasks");
      setTasks(list);
      setSelected((prev) => (prev ? list.find((item) => item.id === prev.id) || null : null));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки задач");
    }
  }, []);

  function openTask(task: TaskItem) {
    setSelected(task);
    setEditTitle(task.title);
    setEditDescription(task.description ?? "");
    setEditPriority(task.priority);
    setEditStatus(task.status);
    setNewCheckItem("");
    setError(null);
  }

  async function handleSaveTask(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !canWrite) return;
    setSavingEdit(true);
    setError(null);
    try {
      await apiFetch(`/tasks/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: editTitle.trim(),
          description: editDescription.trim() || null,
          priority: editPriority,
          status: editStatus,
        }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка сохранения задачи");
    } finally {
      setSavingEdit(false);
    }
  }

  async function toggleCheckItem(item: ChecklistItem) {
    if (!selected || !canWrite) return;
    try {
      await apiFetch(`/tasks/${selected.id}/checklist`, {
        method: "POST",
        body: JSON.stringify({ item_id: item.id, is_done: !item.is_done }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка обновления чек-листа");
    }
  }

  async function addCheckItem(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !canWrite || !newCheckItem.trim()) return;
    try {
      await apiFetch(`/tasks/${selected.id}/checklist`, {
        method: "POST",
        body: JSON.stringify({ title: newCheckItem.trim() }),
      });
      setNewCheckItem("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка добавления пункта");
    }
  }

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch("/tasks", {
        method: "POST",
        body: JSON.stringify({ title, priority }),
      });
      setTitle("");
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания задачи");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.tasks}</h1>
          {hasPermission("tasks.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>Новая задача</span>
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
            className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap gap-3"
          >
            <input
              required
              placeholder="Название поручения"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="flex-1 min-w-[240px] rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="LOW">Низкий</option>
              <option value="MEDIUM">Средний</option>
              <option value="HIGH">Высокий</option>
              <option value="URGENT">Срочный</option>
            </select>
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
            >
              Создать
            </button>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm divide-y divide-slate-100">
          {tasks.map((task) => (
            <div
              key={task.id}
              onClick={() => openTask(task)}
              className="p-4 flex items-center justify-between gap-4 hover:bg-emerald-50/40 cursor-pointer transition-colors"
            >
              <div>
                <div className="font-medium text-slate-900">{task.title}</div>
                <div className="text-xs text-slate-500 mt-0.5">
                  Приоритет: {labelOf(TASK_PRIORITY_LABELS, task.priority)} | Статус:{" "}
                  {labelOf(TASK_STATUS_LABELS, task.status)}
                  {task.checklist && task.checklist.length > 0
                    ? ` | Чек-лист: ${task.checklist.filter((c) => c.is_done).length}/${task.checklist.length}`
                    : ""}
                </div>
              </div>
              {task.status !== "DONE" && canWrite && (
                <button
                  type="button"
                  onClick={async (e) => {
                    e.stopPropagation();
                    await apiFetch(`/tasks/${task.id}`, {
                      method: "PATCH",
                      body: JSON.stringify({ status: "DONE" }),
                    });
                    await load();
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 text-emerald-700 px-3 py-1.5 text-xs font-medium"
                >
                  <CheckCircle2 className="w-4 h-4" /> Завершить
                </button>
              )}
            </div>
          ))}
        </div>

        <DetailModal
          open={Boolean(selected)}
          onClose={() => setSelected(null)}
          title={selected ? selected.title : "Задача"}
          subtitle={
            selected?.due_at
              ? `Срок: ${new Date(selected.due_at).toLocaleString("ru-RU")}`
              : undefined
          }
          badge={selected ? labelOf(TASK_STATUS_LABELS, selected.status) : undefined}
          size="md"
        >
          {selected && (
            <div className="space-y-5">
              <form onSubmit={handleSaveTask} className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Название</label>
                  <input
                    required
                    disabled={!canWrite}
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Описание</label>
                  <textarea
                    rows={3}
                    disabled={!canWrite}
                    value={editDescription}
                    onChange={(e) => setEditDescription(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">
                      Приоритет
                    </label>
                    <select
                      disabled={!canWrite}
                      value={editPriority}
                      onChange={(e) => setEditPriority(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                    >
                      <option value="LOW">Низкий</option>
                      <option value="MEDIUM">Средний</option>
                      <option value="HIGH">Высокий</option>
                      <option value="URGENT">Срочный</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">Статус</label>
                    <select
                      disabled={!canWrite}
                      value={editStatus}
                      onChange={(e) => setEditStatus(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                    >
                      <option value="OPEN">Открыта</option>
                      <option value="IN_PROGRESS">В работе</option>
                      <option value="DONE">Завершена</option>
                      <option value="CANCELLED">Отменена</option>
                    </select>
                  </div>
                </div>
                {canWrite && (
                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={savingEdit}
                      className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-xs font-medium"
                    >
                      <Save className="w-4 h-4" /> Сохранить
                    </button>
                  </div>
                )}
              </form>

              <div className="border-t border-slate-200 pt-4 space-y-2.5">
                <h4 className="text-sm font-semibold text-slate-800">
                  Чек-лист ({selected.checklist?.length || 0})
                </h4>
                {(selected.checklist || []).map((item) => (
                  <label
                    key={item.id}
                    className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs cursor-pointer hover:bg-slate-50"
                  >
                    <input
                      type="checkbox"
                      disabled={!canWrite}
                      checked={item.is_done}
                      onChange={() => toggleCheckItem(item)}
                    />
                    <span className={item.is_done ? "line-through text-slate-400" : "text-slate-800"}>
                      {item.title}
                    </span>
                  </label>
                ))}

                {canWrite && (
                  <form onSubmit={addCheckItem} className="flex gap-2 pt-1">
                    <input
                      placeholder="Добавить пункт чек-листа..."
                      value={newCheckItem}
                      onChange={(e) => setNewCheckItem(e.target.value)}
                      className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                    />
                    <button
                      type="submit"
                      className="rounded-lg bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 text-xs font-medium"
                    >
                      Добавить
                    </button>
                  </form>
                )}
              </div>
            </div>
          )}
        </DetailModal>
      </div>
    </AppShell>
  );
}
