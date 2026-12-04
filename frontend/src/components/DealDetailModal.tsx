"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, Calendar, CheckSquare, Clock, Save } from "lucide-react";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface TreatmentObjectOut {
  id: string;
  counterparty_id: string;
  name: string;
  address: string;
  object_type: string;
  area_sqm: string;
}

interface DealDetail {
  id: string;
  deal_number: string;
  title: string;
  counterparty_id: string;
  manager_id: string;
  stage: string;
  budget_kzt: string;
  lead_source: string | null;
  loss_reason: string | null;
  expected_close_date: string | null;
  objects: TreatmentObjectOut[];
  created_at: string;
  updated_at: string;
}

interface StageHistoryItem {
  id: string;
  from_stage: string | null;
  to_stage: string;
  changed_by: string;
  comment: string | null;
  changed_at: string;
}

interface DealDetailModalProps {
  dealId: string | null;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
  stages: { code: string; label: string }[];
  counterparties: { id: string; name: string }[];
}

export function DealDetailModal({
  dealId,
  onClose,
  onChanged,
  stages,
  counterparties,
}: DealDetailModalProps) {
  const { hasPermission } = useAuth();
  const canEdit = hasPermission("crm.deals.write");

  const [deal, setDeal] = useState<DealDetail | null>(null);
  const [history, setHistory] = useState<StageHistoryItem[]>([]);
  const [allObjects, setAllObjects] = useState<TreatmentObjectOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [budget, setBudget] = useState("0");
  const [leadSource, setLeadSource] = useState("");
  const [expectedCloseDate, setExpectedCloseDate] = useState("");
  const [selectedObjectIds, setSelectedObjectIds] = useState<string[]>([]);

  const [targetStage, setTargetStage] = useState("");
  const [stageComment, setStageComment] = useState("");
  const [lossReason, setLossReason] = useState("");

  const loadDetail = useCallback(async (preserveMessages = false) => {
    if (!dealId) return;
    setLoading(true);
    setError(null);
    if (!preserveMessages) {
      setSuccessMsg(null);
    }
    try {
      const [detailData, historyData, objectsData] = await Promise.all([
        apiFetch<DealDetail>(`/deals/${dealId}`),
        apiFetch<StageHistoryItem[]>(`/deals/${dealId}/history`),
        apiFetch<TreatmentObjectOut[]>("/objects").catch(() => []),
      ]);
      setDeal(detailData);
      setHistory(historyData);
      setAllObjects(objectsData);
      setTitle(detailData.title);
      setBudget(String(detailData.budget_kzt ?? "0"));
      setLeadSource(detailData.lead_source ?? "");
      setExpectedCloseDate(detailData.expected_close_date ?? "");
      setSelectedObjectIds(detailData.objects.map((o) => o.id));
      setTargetStage(detailData.stage);
      setLossReason(detailData.loss_reason ?? "");
      setStageComment("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки карточки сделки");
    } finally {
      setLoading(false);
    }
  }, [dealId]);

  useEffect(() => {
    if (dealId) {
      loadDetail();
    } else {
      setDeal(null);
    }
  }, [dealId, loadDetail]);

  const cpName =
    counterparties.find((c) => c.id === deal?.counterparty_id)?.name ??
    deal?.counterparty_id ??
    "—";
  const stageLabel = stages.find((s) => s.code === deal?.stage)?.label ?? deal?.stage ?? "";
  const stageMap = new Map(stages.map((s) => [s.code, s.label]));

  const counterpartyObjects = allObjects.filter(
    (o) =>
      o.counterparty_id === deal?.counterparty_id || selectedObjectIds.includes(o.id)
  );

  function toggleObject(objId: string) {
    setSelectedObjectIds((prev) =>
      prev.includes(objId) ? prev.filter((id) => id !== objId) : [...prev, objId]
    );
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!deal) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiFetch(`/deals/${deal.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title,
          budget_kzt: budget || "0",
          lead_source: leadSource.trim() || null,
          expected_close_date: expectedCloseDate || null,
          object_ids: selectedObjectIds,
        }),
      });
      await Promise.all([loadDetail(true), Promise.resolve(onChanged())]);
      setSuccessMsg("Изменения по сделке сохранены");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка сохранения сделки");
    } finally {
      setSaving(false);
    }
  }

  async function handleMoveStage(e: React.FormEvent) {
    e.preventDefault();
    if (!deal || targetStage === deal.stage) return;
    if (targetStage === "LOST" && !lossReason.trim()) {
      setError("Укажите причину отказа для этапа «Отказ»");
      return;
    }
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiFetch(`/deals/${deal.id}/move-stage`, {
        method: "POST",
        body: JSON.stringify({
          to_stage: targetStage,
          comment: stageComment.trim() || null,
          loss_reason: targetStage === "LOST" ? lossReason.trim() : null,
        }),
      });
      await Promise.all([loadDetail(true), Promise.resolve(onChanged())]);
      setSuccessMsg("Этап сделки обновлён");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка смены этапа");
    } finally {
      setSaving(false);
    }
  }

  return (
    <DetailModal
      open={Boolean(dealId)}
      onClose={onClose}
      title={deal ? deal.title : "Карточка сделки"}
      subtitle={deal ? `${deal.deal_number} • ${cpName}` : undefined}
      badge={stageLabel || undefined}
      size="lg"
    >
      {loading && !deal ? (
        <div className="py-12 text-center text-sm text-slate-500">Загрузка данных сделки...</div>
      ) : !deal ? (
        <div className="py-6 text-sm text-red-600">{error || "Сделка не найдена"}</div>
      ) : (
        <div className="space-y-6">
          {error && (
            <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
              {error}
            </div>
          )}
          {successMsg && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
              {successMsg}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
              <div className="text-slate-500 flex items-center gap-1">
                <Building2 className="w-3.5 h-3.5" /> Контрагент
              </div>
              <div className="font-semibold text-slate-900 mt-1">{cpName}</div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
              <div className="text-slate-500 flex items-center gap-1">
                <Calendar className="w-3.5 h-3.5" /> Создана
              </div>
              <div className="font-semibold text-slate-900 mt-1">
                {new Date(deal.created_at).toLocaleString("ru-RU")}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
              <div className="text-slate-500">Бюджет сделки</div>
              <div className="font-bold text-emerald-700 text-sm mt-1">
                {Number(deal.budget_kzt).toLocaleString("ru-RU")} ₸
              </div>
            </div>
          </div>

          <form onSubmit={handleSave} className="space-y-4 border border-slate-200 rounded-xl p-4">
            <h4 className="text-sm font-semibold text-slate-800">Параметры сделки</h4>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Название</label>
                <input
                  required
                  disabled={!canEdit}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Бюджет (KZT)
                </label>
                <input
                  type="number"
                  min={0}
                  step="0.01"
                  disabled={!canEdit}
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Источник лида
                </label>
                <input
                  disabled={!canEdit}
                  placeholder="Сайт, рекомендация, тендер..."
                  value={leadSource}
                  onChange={(e) => setLeadSource(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  План. дата закрытия
                </label>
                <input
                  type="date"
                  disabled={!canEdit}
                  value={expectedCloseDate}
                  onChange={(e) => setExpectedCloseDate(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
            </div>

            <div>
              <div className="text-xs font-medium text-slate-600 mb-1.5 flex items-center gap-1">
                <CheckSquare className="w-3.5 h-3.5" /> Привязанные объекты обработки (
                {selectedObjectIds.length})
              </div>
              {counterpartyObjects.length === 0 ? (
                <div className="text-xs text-slate-400">
                  У этого контрагента пока нет объектов обработки
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 max-h-40 overflow-y-auto">
                  {counterpartyObjects.map((obj) => (
                    <label
                      key={obj.id}
                      className="flex items-start gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs hover:bg-slate-50 cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        disabled={!canEdit}
                        checked={selectedObjectIds.includes(obj.id)}
                        onChange={() => toggleObject(obj.id)}
                        className="mt-0.5 rounded border-slate-300 text-emerald-600"
                      />
                      <div>
                        <div className="font-medium text-slate-800">{obj.name}</div>
                        <div className="text-slate-500">
                          {obj.address} • {obj.area_sqm} м²
                        </div>
                      </div>
                    </label>
                  ))}
                </div>
              )}
            </div>

            {canEdit && (
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-sm font-medium"
                >
                  <Save className="w-4 h-4" />
                  <span>Сохранить изменения</span>
                </button>
              </div>
            )}
          </form>

          {canEdit && (
            <form
              onSubmit={handleMoveStage}
              className="space-y-3 border border-slate-200 rounded-xl p-4 bg-slate-50/70"
            >
              <h4 className="text-sm font-semibold text-slate-800">Смена этапа воронки</h4>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <select
                  value={targetStage}
                  onChange={(e) => setTargetStage(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  {stages.map((s) => (
                    <option key={s.code} value={s.code}>
                      {s.label}
                    </option>
                  ))}
                </select>
                <input
                  placeholder="Комментарий к переходу"
                  value={stageComment}
                  onChange={(e) => setStageComment(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm md:col-span-2"
                />
              </div>
              {targetStage === "LOST" && (
                <input
                  required
                  placeholder="Причина отказа (обязательно)"
                  value={lossReason}
                  onChange={(e) => setLossReason(e.target.value)}
                  className="w-full rounded-lg border border-red-300 bg-white px-3 py-2 text-sm"
                />
              )}
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={saving || targetStage === deal.stage}
                  className="rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white px-4 py-2 text-xs font-medium"
                >
                  Перевести этап
                </button>
              </div>
            </form>
          )}

          <div>
            <h4 className="text-sm font-semibold text-slate-800 mb-2 flex items-center gap-1.5">
              <Clock className="w-4 h-4 text-slate-500" /> История изменений этапов
            </h4>
            {history.length === 0 ? (
              <div className="text-xs text-slate-400">История переходов пуста</div>
            ) : (
              <div className="space-y-2">
                {history.map((h) => (
                  <div
                    key={h.id}
                    className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2"
                  >
                    <div>
                      <span className="font-medium text-slate-700">
                        {h.from_stage ? stageMap.get(h.from_stage) || h.from_stage : "Старт"}
                      </span>{" "}
                      →{" "}
                      <span className="font-semibold text-emerald-700">
                        {stageMap.get(h.to_stage) || h.to_stage}
                      </span>
                      {h.comment && (
                        <span className="text-slate-500 ml-2">({h.comment})</span>
                      )}
                    </div>
                    <span className="text-slate-400">
                      {new Date(h.changed_at).toLocaleString("ru-RU")}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </DetailModal>
  );
}
