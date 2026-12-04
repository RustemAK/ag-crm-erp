"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, FileSignature, Link2, Plus, RotateCcw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DocumentDetailModal } from "@/components/DocumentDetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { DOC_STATUS_LABELS, DOC_TYPE_LABELS, labelOf } from "@/lib/labels";

interface DocItem {
  id: string;
  doc_number: string;
  doc_type: string;
  title: string;
  status: string;
  amount_kzt: string | null;
  verify_hash: string | null;
}

interface TemplateItem {
  id: string;
  code: string;
  doc_type: string;
  name: string;
}

interface CounterpartyOption {
  id: string;
  name: string;
  bin_iin: string;
}

async function signWithNcaLayer(base64Data: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket("wss://127.0.0.1:13579/");
    ws.onopen = () => {
      ws.send(
        JSON.stringify({
          module: "kz.gov.pki.knca.commonUtils",
          method: "createCMSSignatureFromBase64",
          args: ["PKCS12", "SIGNATURE", base64Data, true],
        })
      );
    };
    ws.onmessage = (event) => {
      try {
        const res = JSON.parse(event.data);
        if (res.code === "200" && res.responseObject) {
          ws.close();
          resolve(res.responseObject);
        } else if (res.code && res.code !== "200") {
          ws.close();
          reject(new Error(res.message || `NCALayer error ${res.code}`));
        }
      } catch (e) {
        ws.close();
        reject(e);
      }
    };
    ws.onerror = () => {
      reject(new Error("Не удалось подключиться к локальному NCALayer (127.0.0.1:13579)"));
    };
  });
}

export default function DocumentsApprovalsPage() {
  const { t, hasPermission } = useAuth();
  const [docs, setDocs] = useState<DocItem[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [counterparties, setCounterparties] = useState<CounterpartyOption[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [templateId, setTemplateId] = useState("");
  const [cpId, setCpId] = useState("");
  const [title, setTitle] = useState("");
  const [amount, setAmount] = useState("100000");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [docsRes, tplRes, cpRes] = await Promise.all([
        apiFetch<{ items: DocItem[] }>("/documents?limit=100"),
        apiFetch<TemplateItem[]>("/document-templates").catch(() => []),
        apiFetch<{ items: CounterpartyOption[] }>("/counterparties?limit=200").catch(() => ({ items: [] })),
      ]);
      setDocs(docsRes.items);
      setTemplates(tplRes);
      setCounterparties(cpRes.items);
      if (!templateId && tplRes.length > 0) setTemplateId(tplRes[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки документов");
    }
  }, [templateId]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const tpl = templates.find((x) => x.id === templateId);
    if (!tpl) return;
    try {
      await apiFetch("/documents", {
        method: "POST",
        body: JSON.stringify({
          doc_type: tpl.doc_type,
          title,
          template_id: tpl.id,
          counterparty_id: cpId || null,
          amount_kzt: amount || null,
        }),
      });
      setTitle("");
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания документа");
    }
  }

  async function handleNcaLayerSign(docId: string) {
    setError(null);
    setInfo(null);
    try {
      const payload = await apiFetch<{
        signing_session_id: string;
        pdf_base64: string;
      }>(`/documents/${docId}/sign-payload`);
      const cms = await signWithNcaLayer(payload.pdf_base64);
      await apiFetch("/eds/ncalayer/verify", {
        method: "POST",
        body: JSON.stringify({
          session_id: payload.signing_session_id,
          cms_base64: cms,
        }),
      });
      setInfo("Документ успешно подписан ЭЦП через NCALayer!");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка подписания NCALayer");
    }
  }

  async function handleExternalLink(docId: string) {
    const bin = window.prompt("Введите ожидаемый БИН/ИИН подписанта (12 цифр):");
    if (!bin || bin.length !== 12) return;
    try {
      const res = await apiFetch<{ sign_url: string }>(`/documents/${docId}/external-sign-link`, {
        method: "POST",
        body: JSON.stringify({ expected_bin_iin: bin, signer_type: "COUNTERPARTY" }),
      });
      setInfo(`Одноразовая ссылка для eGov Mobile QR: ${res.sign_url}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка выпуска ссылки");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.nav.approvals}</h1>
          {hasPermission("documents.write") && hasPermission("documents.templates.read") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>Создать из шаблона</span>
            </button>
          )}
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
            {error}
          </div>
        )}
        {info && (
          <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800 break-all">
            {info}
          </div>
        )}

        {showCreate && (
          <form
            onSubmit={handleCreate}
            className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm grid grid-cols-1 md:grid-cols-4 gap-3"
          >
            <select
              value={templateId}
              onChange={(e) => setTemplateId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {templates.map((tpl) => (
                <option key={tpl.id} value={tpl.id}>
                  {tpl.name}
                </option>
              ))}
            </select>
            <input
              required
              placeholder="Название документа"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={cpId}
              onChange={(e) => setCpId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Без контрагента</option>
              {counterparties.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.bin_iin})
                </option>
              ))}
            </select>
            <input
              type="number"
              placeholder="Сумма KZT"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <div className="md:col-span-4">
              <button
                type="submit"
                className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
              >
                Сгенерировать PDF
              </button>
            </div>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Номер</th>
                <th className="px-4 py-3">Тип</th>
                <th className="px-4 py-3">Название</th>
                <th className="px-4 py-3">Статус</th>
                <th className="px-4 py-3">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {docs.map((d) => (
                <tr
                  key={d.id}
                  onClick={() => setSelectedDocId(d.id)}
                  className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                >
                  <td className="px-4 py-3 font-mono text-xs">{d.doc_number}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {labelOf(DOC_TYPE_LABELS, d.doc_type)}
                  </td>
                  <td className="px-4 py-3 font-medium text-slate-900">{d.title}</td>
                  <td className="px-4 py-3">
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-800">
                      {labelOf(DOC_STATUS_LABELS, d.status)}
                    </span>
                  </td>
                  <td
                    className="px-4 py-3 flex flex-wrap gap-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {d.status === "DRAFT" && hasPermission("documents.submit_approval") && (
                      <button
                        type="button"
                        onClick={async () => {
                          setError(null);
                          try {
                            await apiFetch(`/documents/${d.id}/submit-approval`, { method: "POST" });
                            await load();
                          } catch (err) {
                            setError(err instanceof ApiError ? err.message : "Ошибка отправки на согласование");
                          }
                        }}
                        className="px-2.5 py-1 rounded bg-blue-50 text-blue-700 text-xs font-medium"
                      >
                        На согласование
                      </button>
                    )}
                    {d.status === "IN_APPROVAL" && hasPermission("documents.approve") && (
                      <>
                        <button
                          type="button"
                          onClick={async () => {
                            setError(null);
                            try {
                              await apiFetch(`/documents/${d.id}/approve`, { method: "POST" });
                              await load();
                            } catch (err) {
                              setError(err instanceof ApiError ? err.message : "Ошибка согласования");
                            }
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-50 text-emerald-700 text-xs font-medium"
                        >
                          <Check className="w-3 h-3" /> Согласовать
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            const comment = window.prompt("Комментарий доработки:");
                            if (comment === null) return;
                            setError(null);
                            try {
                              await apiFetch(`/documents/${d.id}/request-changes`, {
                                method: "POST",
                                body: JSON.stringify({ comment: comment || "На доработку" }),
                              });
                              await load();
                            } catch (err) {
                              setError(err instanceof ApiError ? err.message : "Ошибка возврата на доработку");
                            }
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-amber-50 text-amber-700 text-xs font-medium"
                        >
                          <RotateCcw className="w-3 h-3" /> Доработка
                        </button>
                      </>
                    )}
                    {(d.status === "APPROVED_FOR_SIGN" || d.status === "PARTIALLY_SIGNED") &&
                      hasPermission("documents.sign_internal") && (
                        <button
                          type="button"
                          onClick={() => handleNcaLayerSign(d.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-600 text-white text-xs font-medium"
                        >
                          <FileSignature className="w-3 h-3" /> Подписать (NCALayer)
                        </button>
                      )}
                    {(d.status === "APPROVED_FOR_SIGN" || d.status === "PARTIALLY_SIGNED") &&
                      hasPermission("documents.external_sign_link") && (
                        <button
                          type="button"
                          onClick={() => handleExternalLink(d.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-100 text-slate-700 text-xs font-medium"
                        >
                          <Link2 className="w-3 h-3" /> Ссылка / QR
                        </button>
                      )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <DocumentDetailModal
          documentId={selectedDocId}
          onClose={() => setSelectedDocId(null)}
          onChanged={load}
          counterparties={counterparties}
        />
      </div>
    </AppShell>
  );
}
