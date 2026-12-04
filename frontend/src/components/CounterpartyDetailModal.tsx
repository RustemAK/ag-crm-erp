"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Landmark, Plus, Save, UserCheck } from "lucide-react";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { COUNTERPARTY_TYPE_LABELS, labelOf } from "@/lib/labels";

interface ContactOut {
  id: string;
  counterparty_id: string;
  full_name: string;
  position: string | null;
  phone: string | null;
  email: string | null;
  is_primary: boolean;
  notes: string | null;
}

interface CounterpartyDetail {
  id: string;
  type: string;
  name: string;
  short_name: string | null;
  bin_iin: string;
  legal_address: string | null;
  actual_address: string | null;
  bank_name: string | null;
  bik: string | null;
  iik: string | null;
  kbe: string | null;
  director_name: string | null;
  director_position: string | null;
  phone: string | null;
  email: string | null;
  notes: string | null;
  contacts: ContactOut[];
  created_at: string;
}

interface CounterpartyDetailModalProps {
  counterpartyId: string | null;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
}

export function CounterpartyDetailModal({
  counterpartyId,
  onClose,
  onChanged,
}: CounterpartyDetailModalProps) {
  const { hasPermission } = useAuth();
  const canWriteProfile = hasPermission("crm.counterparties.write");
  const canEditRequisites = hasPermission("crm.counterparties.edit_requisites");

  const [cp, setCp] = useState<CounterpartyDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [type, setType] = useState("LEGAL");
  const [name, setName] = useState("");
  const [shortName, setShortName] = useState("");
  const [legalAddress, setLegalAddress] = useState("");
  const [actualAddress, setActualAddress] = useState("");
  const [directorName, setDirectorName] = useState("");
  const [directorPosition, setDirectorPosition] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [notes, setNotes] = useState("");

  const [bankName, setBankName] = useState("");
  const [bik, setBik] = useState("");
  const [iik, setIik] = useState("");
  const [kbe, setKbe] = useState("");

  const [contactName, setContactName] = useState("");
  const [contactPosition, setContactPosition] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPrimary, setContactPrimary] = useState(false);

  const loadDetail = useCallback(async (preserveMessages = false) => {
    if (!counterpartyId) return;
    setLoading(true);
    setError(null);
    if (!preserveMessages) {
      setSuccessMsg(null);
    }
    try {
      const data = await apiFetch<CounterpartyDetail>(`/counterparties/${counterpartyId}`);
      setCp(data);
      setType(data.type);
      setName(data.name);
      setShortName(data.short_name ?? "");
      setLegalAddress(data.legal_address ?? "");
      setActualAddress(data.actual_address ?? "");
      setDirectorName(data.director_name ?? "");
      setDirectorPosition(data.director_position ?? "");
      setPhone(data.phone ?? "");
      setEmail(data.email ?? "");
      setNotes(data.notes ?? "");
      setBankName(data.bank_name ?? "");
      setBik(data.bik ?? "");
      setIik(data.iik ?? "");
      setKbe(data.kbe ?? "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки контрагента");
    } finally {
      setLoading(false);
    }
  }, [counterpartyId]);

  useEffect(() => {
    if (counterpartyId) {
      loadDetail();
    } else {
      setCp(null);
    }
  }, [counterpartyId, loadDetail]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!cp || (!canWriteProfile && !canEditRequisites)) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);

    const payload: Record<string, string | null> = {};
    if (canWriteProfile) {
      payload.type = type;
      payload.name = name.trim();
      payload.short_name = shortName.trim() || null;
      payload.legal_address = legalAddress.trim() || null;
      payload.actual_address = actualAddress.trim() || null;
      payload.director_name = directorName.trim() || null;
      payload.director_position = directorPosition.trim() || null;
      payload.phone = phone.trim() || null;
      payload.email = email.trim() || null;
      payload.notes = notes.trim() || null;
    }
    if (canEditRequisites) {
      payload.bank_name = bankName.trim() || null;
      payload.bik = bik.trim() || null;
      payload.iik = iik.trim() || null;
      payload.kbe = kbe.trim() || null;
    }

    try {
      await apiFetch(`/counterparties/${cp.id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      await Promise.all([loadDetail(true), Promise.resolve(onChanged())]);
      setSuccessMsg("Карточка контрагента обновлена");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка сохранения контрагента");
    } finally {
      setSaving(false);
    }
  }

  async function handleAddContact(e: React.FormEvent) {
    e.preventDefault();
    if (!cp || !contactName.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/counterparties/${cp.id}/contacts`, {
        method: "POST",
        body: JSON.stringify({
          full_name: contactName.trim(),
          position: contactPosition.trim() || null,
          phone: contactPhone.trim() || null,
          email: contactEmail.trim() || null,
          is_primary: contactPrimary,
        }),
      });
      setContactName("");
      setContactPosition("");
      setContactPhone("");
      setContactEmail("");
      setContactPrimary(false);
      await loadDetail(true);
      setSuccessMsg("Контактное лицо добавлено");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка добавления контакта");
    } finally {
      setSaving(false);
    }
  }

  return (
    <DetailModal
      open={Boolean(counterpartyId)}
      onClose={onClose}
      title={cp ? cp.name : "Карточка контрагента"}
      subtitle={cp ? `БИН / ИИН: ${cp.bin_iin}` : undefined}
      badge={cp ? labelOf(COUNTERPARTY_TYPE_LABELS, cp.type) : undefined}
      size="lg"
    >
      {loading && !cp ? (
        <div className="py-12 text-center text-sm text-slate-500">Загрузка данных контрагента...</div>
      ) : !cp ? (
        <div className="py-6 text-sm text-red-600">{error || "Контрагент не найден"}</div>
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

          <form onSubmit={handleSave} className="space-y-5">
            <div className="border border-slate-200 rounded-xl p-4 space-y-3">
              <h4 className="text-sm font-semibold text-slate-800">Основные сведения</h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Тип</label>
                  <select
                    disabled={!canWriteProfile}
                    value={type}
                    onChange={(e) => setType(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  >
                    <option value="LEGAL">ТОО / АО (Юрлицо)</option>
                    <option value="IE">ИП</option>
                    <option value="INDIVIDUAL">Физлицо</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">БИН / ИИН</label>
                  <input
                    disabled
                    value={cp.bin_iin}
                    className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-mono text-slate-600"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Полное наименование
                  </label>
                  <input
                    required
                    disabled={!canWriteProfile}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Краткое наименование
                  </label>
                  <input
                    disabled={!canWriteProfile}
                    value={shortName}
                    onChange={(e) => setShortName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Телефон</label>
                  <input
                    disabled={!canWriteProfile}
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Email</label>
                  <input
                    type="email"
                    disabled={!canWriteProfile}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Руководитель (ФИО)
                  </label>
                  <input
                    disabled={!canWriteProfile}
                    value={directorName}
                    onChange={(e) => setDirectorName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Должность руководителя
                  </label>
                  <input
                    disabled={!canWriteProfile}
                    value={directorPosition}
                    onChange={(e) => setDirectorPosition(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Юридический адрес
                  </label>
                  <input
                    disabled={!canWriteProfile}
                    value={legalAddress}
                    onChange={(e) => setLegalAddress(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Фактический адрес
                  </label>
                  <input
                    disabled={!canWriteProfile}
                    value={actualAddress}
                    onChange={(e) => setActualAddress(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-medium text-slate-600 mb-1">Примечания</label>
                  <textarea
                    rows={2}
                    disabled={!canWriteProfile}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                  />
                </div>
              </div>
            </div>

            <div className="border border-slate-200 rounded-xl p-4 space-y-3 bg-slate-50/60">
              <h4 className="text-sm font-semibold text-slate-800 flex items-center gap-1.5">
                <Landmark className="w-4 h-4 text-slate-500" /> Банковские реквизиты
              </h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Банк</label>
                  <input
                    disabled={!canEditRequisites}
                    value={bankName}
                    onChange={(e) => setBankName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">БИК</label>
                  <input
                    disabled={!canEditRequisites}
                    value={bik}
                    onChange={(e) => setBik(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">ИИК (IBAN)</label>
                  <input
                    disabled={!canEditRequisites}
                    value={iik}
                    onChange={(e) => setIik(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono disabled:bg-slate-100"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">КБе</label>
                  <input
                    disabled={!canEditRequisites}
                    value={kbe}
                    onChange={(e) => setKbe(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono disabled:bg-slate-100"
                  />
                </div>
              </div>
            </div>

            {(canWriteProfile || canEditRequisites) && (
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

          <div className="border border-slate-200 rounded-xl p-4 space-y-3">
            <h4 className="text-sm font-semibold text-slate-800 flex items-center gap-1.5">
              <UserCheck className="w-4 h-4 text-slate-500" /> Контактные лица (
              {cp.contacts.length})
            </h4>
            {cp.contacts.length === 0 ? (
              <div className="text-xs text-slate-400">Контактные лица не добавлены</div>
            ) : (
              <div className="space-y-2">
                {cp.contacts.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2"
                  >
                    <div>
                      <span className="font-semibold text-slate-900">{c.full_name}</span>
                      {c.position && <span className="text-slate-500 ml-2">{c.position}</span>}
                      {c.is_primary && (
                        <span className="ml-2 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-700 font-medium">
                          Основной
                        </span>
                      )}
                    </div>
                    <div className="text-slate-600">
                      {[c.phone, c.email].filter(Boolean).join(" • ") || "—"}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {canWriteProfile && (
              <form
                onSubmit={handleAddContact}
                className="pt-3 border-t border-slate-200 grid grid-cols-1 md:grid-cols-5 gap-2 items-center"
              >
                <input
                  required
                  placeholder="ФИО контакта"
                  value={contactName}
                  onChange={(e) => setContactName(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                />
                <input
                  placeholder="Должность"
                  value={contactPosition}
                  onChange={(e) => setContactPosition(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                />
                <input
                  placeholder="Телефон"
                  value={contactPhone}
                  onChange={(e) => setContactPhone(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                />
                <input
                  type="email"
                  placeholder="Email"
                  value={contactEmail}
                  onChange={(e) => setContactEmail(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                />
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-1 text-xs text-slate-600">
                    <input
                      type="checkbox"
                      checked={contactPrimary}
                      onChange={(e) => setContactPrimary(e.target.checked)}
                    />
                    Осн.
                  </label>
                  <button
                    type="submit"
                    disabled={saving}
                    className="inline-flex items-center gap-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-white px-2.5 py-1.5 text-xs font-medium"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    Добавить
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </DetailModal>
  );
}
