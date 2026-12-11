"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Wallet } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { INVOICE_STATUS_LABELS, labelOf } from "@/lib/labels";

interface Invoice {
  id: string;
  invoice_number: string;
  counterparty_id: string;
  issue_date: string;
  due_date: string;
  amount_kzt: string;
  paid_amount_kzt: string;
  payment_status: string;
}

interface PaymentItem {
  id: string;
  invoice_id: string;
  payment_date: string;
  amount_kzt: string;
  reference_number: string | null;
  source: string;
  created_at: string;
}

interface InvoiceDetail extends Invoice {
  deal_id: string | null;
  contract_doc_id: string | null;
  avr_doc_id: string | null;
  payments: PaymentItem[];
}

interface CounterpartyOption {
  id: string;
  name: string;
}

export default function InvoicesPage() {
  const { t, hasPermission } = useAuth();
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [counterparties, setCounterparties] = useState<CounterpartyOption[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [cpId, setCpId] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [amount, setAmount] = useState("100000");
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<InvoiceDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [payAmount, setPayAmount] = useState("");
  const [payRef, setPayRef] = useState("");
  const [savingPay, setSavingPay] = useState(false);

  const loadDetail = useCallback(async (id: string) => {
    setLoadingDetail(true);
    try {
      const data = await apiFetch<InvoiceDetail>(`/invoices/${id}`);
      setDetail(data);
      const rem = Math.max(0, Number(data.amount_kzt) - Number(data.paid_amount_kzt));
      setPayAmount(rem > 0 ? String(rem) : "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки деталей счета");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  function openInvoice(id: string) {
    setSelectedId(id);
    setPayRef("");
    loadDetail(id);
  }

  async function handleModalPayment(e: React.FormEvent) {
    e.preventDefault();
    if (!detail || !payAmount) return;
    setSavingPay(true);
    setError(null);
    try {
      await apiFetch(`/invoices/${detail.id}/payments`, {
        method: "POST",
        body: JSON.stringify({
          payment_date: payDate,
          amount_kzt: payAmount,
          reference_number: payRef.trim() || null,
          source: "MANUAL",
        }),
      });
      setPayRef("");
      await Promise.all([loadDetail(detail.id), load()]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка записи оплаты");
    } finally {
      setSavingPay(false);
    }
  }

  const load = useCallback(async () => {
    try {
      const [invs, cps] = await Promise.all([
        apiFetch<Invoice[]>("/invoices"),
        apiFetch<{ items: CounterpartyOption[] }>("/counterparties?limit=200").catch(() => ({ items: [] })),
      ]);
      setInvoices(invs);
      setCounterparties(cps.items);
      if (cps.items.length > 0) setCpId((prev) => prev || cps.items[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки счетов");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch("/invoices", {
        method: "POST",
        body: JSON.stringify({
          counterparty_id: cpId,
          due_date: dueDate,
          amount_kzt: amount,
        }),
      });
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания счета");
    }
  }

  async function addPayment(invoiceId: string) {
    const val = window.prompt("Сумма оплаты (KZT):");
    if (!val) return;
    try {
      await apiFetch(`/invoices/${invoiceId}/payments`, {
        method: "POST",
        body: JSON.stringify({
          payment_date: new Date().toISOString().slice(0, 10),
          amount_kzt: val,
          source: "MANUAL",
        }),
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка записи оплаты");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.invoices}</h1>
          {hasPermission("billing.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>Выставить счет</span>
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
              type="date"
              required
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="number"
              required
              min={1}
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
            >
              Создать счет
            </button>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Номер</th>
                <th className="px-4 py-3">Срок оплаты</th>
                <th className="px-4 py-3">Сумма</th>
                <th className="px-4 py-3">Оплачено</th>
                <th className="px-4 py-3">Статус</th>
                <th className="px-4 py-3">Действие</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {invoices.map((inv) => (
                <tr
                  key={inv.id}
                  onClick={() => openInvoice(inv.id)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-mono text-xs">{inv.invoice_number}</td>
                  <td className="px-4 py-3 font-mono text-xs">{inv.due_date}</td>
                  <td className="px-4 py-3 font-medium">
                    {Number(inv.amount_kzt).toLocaleString()} ₸
                  </td>
                  <td className="px-4 py-3 text-emerald-700 font-medium">
                    {Number(inv.paid_amount_kzt).toLocaleString()} ₸
                  </td>
                  <td className="px-4 py-3 text-xs">{labelOf(INVOICE_STATUS_LABELS, inv.payment_status)}</td>
                  <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                    {inv.payment_status !== "PAID" && hasPermission("billing.write") && (
                      <button
                        type="button"
                        onClick={() => addPayment(inv.id)}
                        className="text-xs font-medium text-emerald-700 hover:underline"
                      >
                        + Оплата
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <DetailModal
          open={Boolean(selectedId)}
          onClose={() => {
            setSelectedId(null);
            setDetail(null);
          }}
          title={detail ? `Счёт ${detail.invoice_number}` : "Детали счёта"}
          subtitle={
            detail
              ? counterparties.find((c) => c.id === detail.counterparty_id)?.name || undefined
              : undefined
          }
          badge={detail ? labelOf(INVOICE_STATUS_LABELS, detail.payment_status) : undefined}
          size="lg"
        >
          {loadingDetail && !detail ? (
            <div className="py-10 text-center text-sm text-slate-500">Загрузка счёта...</div>
          ) : !detail ? null : (
            <div className="space-y-5">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Выставлен / Срок</div>
                  <div className="font-mono font-semibold text-slate-900 mt-1">
                    {detail.issue_date} → {detail.due_date}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Сумма счёта</div>
                  <div className="font-bold text-slate-900 text-sm mt-1">
                    {Number(detail.amount_kzt).toLocaleString("ru-RU")} ₸
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Оплачено</div>
                  <div className="font-bold text-emerald-700 text-sm mt-1">
                    {Number(detail.paid_amount_kzt).toLocaleString("ru-RU")} ₸
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="text-slate-500">Остаток</div>
                  <div className="font-bold text-amber-700 text-sm mt-1">
                    {Math.max(
                      0,
                      Number(detail.amount_kzt) - Number(detail.paid_amount_kzt)
                    ).toLocaleString("ru-RU")}{" "}
                    ₸
                  </div>
                </div>
              </div>

              <div>
                <h4 className="text-sm font-semibold text-slate-800 mb-2 flex items-center gap-1.5">
                  <Wallet className="w-4 h-4 text-slate-500" /> История платежей (
                  {detail.payments.length})
                </h4>
                {detail.payments.length === 0 ? (
                  <div className="text-xs text-slate-400">Платежей по счёту пока нет</div>
                ) : (
                  <div className="space-y-2">
                    {detail.payments.map((p) => (
                      <div
                        key={p.id}
                        className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs flex items-center justify-between gap-2"
                      >
                        <div>
                          <span className="font-semibold text-emerald-700">
                            {Number(p.amount_kzt).toLocaleString("ru-RU")} ₸
                          </span>
                          <span className="text-slate-500 ml-2">({p.source})</span>
                          {p.reference_number && (
                            <span className="text-slate-500 ml-2 font-mono">
                              Платёжка: {p.reference_number}
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-slate-500">{p.payment_date}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {detail.payment_status !== "PAID" && hasPermission("billing.write") && (
                <form
                  onSubmit={handleModalPayment}
                  className="border border-slate-200 rounded-xl p-4 bg-slate-50/70 space-y-3"
                >
                  <h4 className="text-sm font-semibold text-slate-800">Зафиксировать оплату</h4>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <input
                      type="date"
                      required
                      value={payDate}
                      onChange={(e) => setPayDate(e.target.value)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                    <input
                      type="number"
                      required
                      min={1}
                      step="0.01"
                      placeholder="Сумма (KZT)"
                      value={payAmount}
                      onChange={(e) => setPayAmount(e.target.value)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                    <input
                      placeholder="Номер платёжки (необяз.)"
                      value={payRef}
                      onChange={(e) => setPayRef(e.target.value)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={savingPay}
                      className="rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-xs font-medium"
                    >
                      Добавить оплату
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}
        </DetailModal>
      </div>
    </AppShell>
  );
}
