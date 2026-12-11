"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Save } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { FREQUENCY_LABELS, OBJECT_TYPE_LABELS, labelOf } from "@/lib/labels";

interface TreatmentObject {
  id: string;
  counterparty_id: string;
  name: string;
  address: string;
  object_type: string;
  area_sqm: string;
  service_types: string[];
  frequency: string;
  assigned_brigade_id?: string | null;
  notes?: string | null;
}

interface BrigadeOption {
  id: string;
  name: string;
}

interface CounterpartyOption {
  id: string;
  name: string;
}

const SERVICE_OPTIONS = [
  { code: "DISINFECTION", label: "Дезинфекция" },
  { code: "DISINSECTION", label: "Дезинсекция" },
  { code: "DERATIZATION", label: "Дератизация" },
  { code: "FUMIGATION", label: "Фумигация" },
];

export default function ObjectsPage() {
  const { t, hasPermission } = useAuth();
  const canEdit = hasPermission("crm.counterparties.write");
  const [objects, setObjects] = useState<TreatmentObject[]>([]);
  const [counterparties, setCounterparties] = useState<CounterpartyOption[]>([]);
  const [brigades, setBrigades] = useState<BrigadeOption[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [cpId, setCpId] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [objectType, setObjectType] = useState("OFFICE");
  const [area, setArea] = useState("100");
  const [frequency, setFrequency] = useState("MONTHLY");
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<TreatmentObject | null>(null);
  const [editName, setEditName] = useState("");
  const [editAddress, setEditAddress] = useState("");
  const [editType, setEditType] = useState("OFFICE");
  const [editArea, setEditArea] = useState("");
  const [editFrequency, setEditFrequency] = useState("MONTHLY");
  const [editServices, setEditServices] = useState<string[]>([]);
  const [editBrigadeId, setEditBrigadeId] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [editMsg, setEditMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [objs, cps, brigs] = await Promise.all([
        apiFetch<TreatmentObject[]>("/objects"),
        apiFetch<{ items: CounterpartyOption[] }>("/counterparties?limit=200"),
        apiFetch<BrigadeOption[]>("/hr/brigades").catch(() => []),
      ]);
      setObjects(objs);
      setCounterparties(cps.items);
      setBrigades(brigs);
      if (cps.items.length > 0) setCpId((prev) => prev || cps.items[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки объектов");
    }
  }, []);

  function openObject(obj: TreatmentObject) {
    setSelected(obj);
    setEditName(obj.name);
    setEditAddress(obj.address);
    setEditType(obj.object_type);
    setEditArea(String(obj.area_sqm));
    setEditFrequency(obj.frequency);
    setEditServices(obj.service_types ?? []);
    setEditBrigadeId(obj.assigned_brigade_id ?? "");
    setEditNotes(obj.notes ?? "");
    setEditMsg(null);
    setError(null);
  }

  function toggleEditService(code: string) {
    setEditServices((prev) =>
      prev.includes(code) ? prev.filter((s) => s !== code) : [...prev, code]
    );
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !canEdit) return;
    setSavingEdit(true);
    setError(null);
    setEditMsg(null);
    try {
      const updated = await apiFetch<TreatmentObject>(`/objects/${selected.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editName.trim(),
          address: editAddress.trim(),
          object_type: editType,
          area_sqm: editArea,
          service_types: editServices,
          frequency: editFrequency,
          assigned_brigade_id: editBrigadeId || null,
          notes: editNotes.trim() || null,
        }),
      });
      setSelected(updated);
      setEditMsg("Объект обновлён");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка сохранения объекта");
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
      await apiFetch("/objects", {
        method: "POST",
        body: JSON.stringify({
          counterparty_id: cpId,
          name,
          address,
          object_type: objectType,
          area_sqm: area,
          service_types: ["DISINFECTION", "DERATIZATION"],
          frequency,
        }),
      });
      setShowCreate(false);
      setName("");
      setAddress("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания объекта");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.objects}</h1>
          {hasPermission("crm.counterparties.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>Добавить объект</span>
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
            className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm grid grid-cols-1 md:grid-cols-3 gap-3"
          >
            <select
              required
              value={cpId}
              onChange={(e) => setCpId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Контрагент</option>
              {counterparties.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <input
              required
              placeholder="Название объекта"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              required
              placeholder="Адрес объекта"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={objectType}
              onChange={(e) => setObjectType(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="OFFICE">Офис</option>
              <option value="WAREHOUSE">Склад</option>
              <option value="HORECA">HoReCa</option>
              <option value="PRODUCTION">Производство</option>
              <option value="MEDICAL">Мед. учреждение</option>
              <option value="RESIDENTIAL">Жилой фонд</option>
              <option value="OTHER">Другое</option>
            </select>
            <input
              type="number"
              min={1}
              step="0.01"
              placeholder="Площадь (м²)"
              value={area}
              onChange={(e) => setArea(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={frequency}
              onChange={(e) => setFrequency(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="ONE_TIME">Разовая</option>
              <option value="MONTHLY">Ежемесячно</option>
              <option value="QUARTERLY">Ежеквартально</option>
              <option value="CUSTOM">По графику</option>
            </select>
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
                <th className="px-4 py-3">Объект</th>
                <th className="px-4 py-3">Тип</th>
                <th className="px-4 py-3">Площадь</th>
                <th className="px-4 py-3">Периодичность</th>
                <th className="px-4 py-3">Адрес</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {objects.map((o) => (
                <tr
                  key={o.id}
                  onClick={() => openObject(o)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-medium text-slate-900">{o.name}</td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {labelOf(OBJECT_TYPE_LABELS, o.object_type)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">{o.area_sqm} м²</td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {labelOf(FREQUENCY_LABELS, o.frequency)}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">{o.address}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <DetailModal
          open={Boolean(selected)}
          onClose={() => setSelected(null)}
          title={selected ? selected.name : "Объект обработки"}
          subtitle={
            selected
              ? counterparties.find((c) => c.id === selected.counterparty_id)?.name || undefined
              : undefined
          }
          badge={selected ? labelOf(OBJECT_TYPE_LABELS, selected.object_type) : undefined}
          size="md"
        >
          {selected && (
            <form onSubmit={handleSaveEdit} className="space-y-4">
              {editMsg && (
                <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
                  {editMsg}
                </div>
              )}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Название объекта
                  </label>
                  <input
                    required
                    disabled={!canEdit}
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">Адрес</label>
                  <input
                    required
                    disabled={!canEdit}
                    value={editAddress}
                    onChange={(e) => setEditAddress(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Тип</label>
                  <select
                    disabled={!canEdit}
                    value={editType}
                    onChange={(e) => setEditType(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  >
                    <option value="OFFICE">Офис</option>
                    <option value="WAREHOUSE">Склад</option>
                    <option value="HORECA">HoReCa</option>
                    <option value="PRODUCTION">Производство</option>
                    <option value="MEDICAL">Мед. учреждение</option>
                    <option value="RESIDENTIAL">Жилой фонд</option>
                    <option value="OTHER">Другое</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Площадь (м²)
                  </label>
                  <input
                    type="number"
                    min={1}
                    step="0.01"
                    disabled={!canEdit}
                    value={editArea}
                    onChange={(e) => setEditArea(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Периодичность
                  </label>
                  <select
                    disabled={!canEdit}
                    value={editFrequency}
                    onChange={(e) => setEditFrequency(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  >
                    <option value="ONE_TIME">Разовая</option>
                    <option value="MONTHLY">Ежемесячно</option>
                    <option value="QUARTERLY">Ежеквартально</option>
                    <option value="CUSTOM">По графику</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Закреплённая бригада
                  </label>
                  <select
                    disabled={!canEdit}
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
              </div>

              <div>
                <div className="text-xs font-medium text-slate-600 mb-1.5">Виды обработок</div>
                <div className="grid grid-cols-2 gap-2">
                  {SERVICE_OPTIONS.map((svc) => (
                    <label
                      key={svc.code}
                      className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-1.5 text-xs cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        disabled={!canEdit}
                        checked={editServices.includes(svc.code)}
                        onChange={() => toggleEditService(svc.code)}
                      />
                      <span>{svc.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Примечания</label>
                <textarea
                  rows={2}
                  disabled={!canEdit}
                  value={editNotes}
                  onChange={(e) => setEditNotes(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>

              {canEdit && (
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
