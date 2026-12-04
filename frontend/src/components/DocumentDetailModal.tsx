"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  CheckCircle2,
  Download,
  ExternalLink,
  FileSignature,
  Link2,
  RotateCcw,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { DetailModal } from "./DetailModal";
import { apiFetch, apiFetchBlob, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { APPROVAL_STATUS_LABELS, ROLE_LABELS, labelOf } from "@/lib/labels";

const DOC_TYPE_LABELS: Record<string, string> = {
  CONTRACT: "Договор",
  ADDENDUM: "Доп. соглашение",
  AVR: "Акт выполненных работ (АВР)",
  INVOICE: "Счёт на оплату",
  CERTIFICATE: "Сертификат",
  SGR: "СГР",
  SANITARY_CONCLUSION: "Сан.-эпид. заключение",
  LICENSE: "Лицензия",
  HR_ORDER: "Кадровый приказ",
  WAREHOUSE_WAYBILL: "Накладная склада",
  OTHER: "Прочий документ",
};

const STATUS_LABELS: Record<string, string> = {
  DRAFT: "Черновик",
  IN_APPROVAL: "На согласовании",
  CHANGES_REQUESTED: "На доработке",
  APPROVED_FOR_SIGN: "Готов к подписанию ЭЦП",
  PARTIALLY_SIGNED: "Подписан 1-й стороной",
  SIGNED: "Подписан обеими сторонами",
  REJECTED: "Отклонён",
  EXPIRED: "Истёк срок",
  CANCELLED: "Отменён",
};

interface DocumentDetail {
  id: string;
  doc_number: string;
  doc_type: string;
  title: string;
  counterparty_id: string | null;
  deal_id: string | null;
  object_id: string | null;
  status: string;
  amount_kzt: string | null;
  issue_date: string | null;
  valid_from: string | null;
  valid_until: string | null;
  requires_eds: boolean;
  verify_hash: string | null;
  created_at: string;
  versions: {
    id: string;
    version_number: number;
    sha256_hash: string;
    file_size_bytes: number;
    comment: string | null;
    created_at: string;
    stamped_s3_key: string | null;
  }[];
  approval_steps: {
    id: string;
    step_order: number;
    approver_role_code: string | null;
    status: string;
    comment: string | null;
    acted_at: string | null;
  }[];
  signatures: {
    id: string;
    signer_type: string;
    cert_subject_cn: string;
    cert_iin: string | null;
    cert_bin: string | null;
    cert_serial_number: string;
    ocsp_status: string;
    signed_at: string;
  }[];
}

interface CounterpartyBrief {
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

export function DocumentDetailModal({
  documentId,
  onClose,
  onChanged,
  counterparties = [],
}: {
  documentId: string | null;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
  counterparties?: CounterpartyBrief[];
}) {
  const { hasPermission } = useAuth();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const loadDoc = useCallback(async () => {
    if (!documentId) return;
    setLoading(true);
    setError(null);
    try {
      const detail = await apiFetch<DocumentDetail>(`/documents/${documentId}`);
      setDoc(detail);
      if (hasPermission("archive.read")) {
        const blob = await apiFetchBlob(`/documents/${documentId}/download?stamped=true`);
        setPdfUrl((prev) => {
          if (prev) URL.revokeObjectURL(prev);
          return URL.createObjectURL(blob);
        });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки документа");
    } finally {
      setLoading(false);
    }
  }, [documentId, hasPermission]);

  useEffect(() => {
    setInfo(null);
    setDoc(null);
    if (documentId) {
      loadDoc();
    } else {
      setPdfUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });
    }
  }, [documentId, loadDoc]);

  useEffect(() => {
    return () => {
      if (pdfUrl) URL.revokeObjectURL(pdfUrl);
    };
  }, [pdfUrl]);

  const cp = doc?.counterparty_id
    ? counterparties.find((c) => c.id === doc.counterparty_id)
    : undefined;

  async function runAction(fn: () => Promise<void>, okMsg?: string) {
    setError(null);
    setInfo(null);
    try {
      await fn();
      if (okMsg) setInfo(okMsg);
      await loadDoc();
      await onChanged();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : "Ошибка операции"
      );
    }
  }

  async function handleNewVersion(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !doc) return;
    const comment = window.prompt("Комментарий к новой версии:") || "Обновлённая редакция";
    const form = new FormData();
    form.append("file", file);
    form.append("comment", comment);
    await runAction(async () => {
      await apiFetch(`/documents/${doc.id}/versions`, {
        method: "POST",
        body: form,
      });
    }, "Загружена новая версия документа");
  }

  return (
    <DetailModal
      open={Boolean(documentId)}
      onClose={onClose}
      size="xl"
      badge={doc ? DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type : undefined}
      subtitle={doc?.doc_number}
      title={doc?.title || "Карточка документа"}
    >
      {loading && !doc && <div className="text-sm text-slate-500">Загрузка документа...</div>}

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

      {doc && (
        <div className="space-y-5">
          {/* Summary cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] uppercase text-slate-400 font-semibold">Статус</div>
              <div className="text-sm font-semibold text-slate-900 mt-1">
                {STATUS_LABELS[doc.status] || doc.status}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] uppercase text-slate-400 font-semibold">Контрагент</div>
              <div className="text-sm font-semibold text-slate-900 mt-1">
                {cp ? `${cp.name} (БИН ${cp.bin_iin})` : doc.counterparty_id ? "Указан" : "Внутренний"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] uppercase text-slate-400 font-semibold">Сумма</div>
              <div className="text-sm font-semibold text-emerald-700 mt-1">
                {doc.amount_kzt ? `${Number(doc.amount_kzt).toLocaleString()} ₸` : "Без суммы"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] uppercase text-slate-400 font-semibold">Срок действия</div>
              <div className="text-sm font-mono text-slate-800 mt-1">
                {doc.issue_date || "—"} → {doc.valid_until || "бессрочно"}
              </div>
            </div>
          </div>

          {/* Action toolbar */}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            {pdfUrl && (
              <a
                href={pdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700"
              >
                <Download className="w-3.5 h-3.5" /> Открыть / Скачать PDF
              </a>
            )}
            {(doc.status === "DRAFT" || doc.status === "CHANGES_REQUESTED") &&
              hasPermission("documents.write") && (
                <label className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700">
                  <Upload className="w-3.5 h-3.5" /> Новая версия (PDF)
                  <input type="file" accept=".pdf" onChange={handleNewVersion} className="hidden" />
                </label>
              )}
            {(doc.status === "DRAFT" || doc.status === "CHANGES_REQUESTED") &&
              hasPermission("documents.submit_approval") && (
                <button
                  type="button"
                  onClick={() =>
                    runAction(
                      () => apiFetch(`/documents/${doc.id}/submit-approval`, { method: "POST" }),
                      "Документ отправлен на согласование"
                    )
                  }
                  className="rounded-lg bg-blue-600 hover:bg-blue-700 text-white px-3 py-2 text-xs font-medium"
                >
                  Отправить на согласование
                </button>
              )}
            {doc.status === "IN_APPROVAL" && hasPermission("documents.approve") && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    runAction(
                      () => apiFetch(`/documents/${doc.id}/approve`, { method: "POST" }),
                      "Шаг согласования подтверждён"
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-3 py-2 text-xs font-medium"
                >
                  <Check className="w-3.5 h-3.5" /> Согласовать
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const comment = window.prompt("Причина возврата на доработку:");
                    if (comment === null) return;
                    runAction(
                      () =>
                        apiFetch(`/documents/${doc.id}/request-changes`, {
                          method: "POST",
                          body: JSON.stringify({ comment: comment || "На доработку" }),
                        }),
                      "Документ возвращён на доработку"
                    );
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-amber-500 hover:bg-amber-600 text-white px-3 py-2 text-xs font-medium"
                >
                  <RotateCcw className="w-3.5 h-3.5" /> На доработку
                </button>
              </>
            )}
            {(doc.status === "APPROVED_FOR_SIGN" || doc.status === "PARTIALLY_SIGNED") &&
              hasPermission("documents.sign_internal") && (
                <button
                  type="button"
                  onClick={() =>
                    runAction(async () => {
                      const payload = await apiFetch<{
                        signing_session_id: string;
                        pdf_base64: string;
                      }>(`/documents/${doc.id}/sign-payload`);
                      const cms = await signWithNcaLayer(payload.pdf_base64);
                      await apiFetch("/eds/ncalayer/verify", {
                        method: "POST",
                        body: JSON.stringify({
                          session_id: payload.signing_session_id,
                          cms_base64: cms,
                        }),
                      });
                    }, "Документ подписан ЭЦП через NCALayer!")
                  }
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-3 py-2 text-xs font-medium"
                >
                  <FileSignature className="w-3.5 h-3.5" /> Подписать (NCALayer)
                </button>
              )}
            {(doc.status === "APPROVED_FOR_SIGN" || doc.status === "PARTIALLY_SIGNED") &&
              hasPermission("documents.external_sign_link") && (
                <button
                  type="button"
                  onClick={() => {
                    const bin = window.prompt(
                      "Ожидаемый БИН/ИИН подписанта (12 цифр):",
                      cp?.bin_iin || ""
                    );
                    if (!bin || bin.length !== 12) return;
                    const pin = window.prompt("Опциональный PIN-код (4-8 символов, или пусто):") || null;
                    runAction(async () => {
                      const res = await apiFetch<{ sign_url: string }>(
                        `/documents/${doc.id}/external-sign-link`,
                        {
                          method: "POST",
                          body: JSON.stringify({
                            expected_bin_iin: bin,
                            signer_type: "COUNTERPARTY",
                            pin_code: pin,
                          }),
                        }
                      );
                      setInfo(`Одноразовая ссылка для подписания (eGov Mobile QR): ${res.sign_url}`);
                    });
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-slate-800 hover:bg-slate-900 text-white px-3 py-2 text-xs font-medium"
                >
                  <Link2 className="w-3.5 h-3.5" /> Выпустить ссылку / QR
                </button>
              )}
            {doc.verify_hash && doc.signatures.length > 0 && (
              <a
                href={`/verify/${doc.verify_hash}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 text-emerald-700 px-3 py-2 text-xs font-medium"
              >
                <ExternalLink className="w-3.5 h-3.5" /> Страница проверки QR
              </a>
            )}
          </div>

          {/* Embedded PDF Viewer */}
          {pdfUrl && (
            <div>
              <div className="text-xs font-semibold uppercase text-slate-500 mb-2">
                Содержимое документа (что согласуем / подписываем)
              </div>
              <iframe
                title={`PDF ${doc.doc_number}`}
                src={pdfUrl}
                className="w-full h-[420px] rounded-xl border border-slate-200 bg-slate-100"
              />
            </div>
          )}

          {/* Approval Steps & EDS Signatures */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="rounded-xl border border-slate-200 p-4 space-y-2.5">
              <div className="text-xs font-semibold uppercase text-slate-500">
                Маршрут согласования ({doc.approval_steps.length})
              </div>
              {doc.approval_steps.length === 0 ? (
                <div className="text-xs text-slate-400">Маршрут согласования ещё не запущен</div>
              ) : (
                doc.approval_steps.map((s) => (
                  <div
                    key={s.id}
                    className="flex items-start justify-between gap-2 text-xs border-b border-slate-100 pb-2 last:border-b-0 last:pb-0"
                  >
                    <div>
                      <div className="font-medium text-slate-800">
                        Шаг {s.step_order}:{" "}
                        {s.approver_role_code ? labelOf(ROLE_LABELS, s.approver_role_code) : "Пользователь"}
                      </div>
                      {s.comment && <div className="text-slate-500 mt-0.5">«{s.comment}»</div>}
                    </div>
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium shrink-0">
                      {labelOf(APPROVAL_STATUS_LABELS, s.status)}
                    </span>
                  </div>
                ))
              )}
            </div>

            <div className="rounded-xl border border-slate-200 p-4 space-y-2.5">
              <div className="text-xs font-semibold uppercase text-slate-500 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
                <span>Подписи ЭЦП РК ({doc.signatures.length})</span>
              </div>
              {doc.signatures.length === 0 ? (
                <div className="text-xs text-slate-400">Документ ещё не подписан ЭЦП</div>
              ) : (
                doc.signatures.map((sig) => (
                  <div
                    key={sig.id}
                    className="rounded-lg bg-emerald-50/70 border border-emerald-200 p-2.5 text-xs space-y-0.5"
                  >
                    <div className="font-semibold text-emerald-900 flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span>{sig.cert_subject_cn}</span>
                    </div>
                    <div className="text-slate-600">
                      БИН: {sig.cert_bin || "—"} | ИИН: {sig.cert_iin || "—"} | OCSP: {sig.ocsp_status}
                    </div>
                    <div className="font-mono text-[11px] text-slate-500">
                      Сертификат: {sig.cert_serial_number} ·{" "}
                      {new Date(sig.signed_at).toLocaleString()}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Versions */}
          <div className="rounded-xl border border-slate-200 p-4 space-y-2">
            <div className="text-xs font-semibold uppercase text-slate-500">
              Версии документа ({doc.versions.length})
            </div>
            <div className="space-y-1.5">
              {doc.versions.map((v) => (
                <div
                  key={v.id}
                  className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 border-b border-slate-100 pb-1.5 last:border-b-0"
                >
                  <div>
                    <span className="font-semibold text-slate-800">v{v.version_number}</span>
                    {v.comment ? ` — ${v.comment}` : ""}
                    {v.stamped_s3_key ? " (со штампом ЭЦП)" : ""}
                  </div>
                  <div className="font-mono text-[11px] text-slate-400">
                    SHA-256: {v.sha256_hash.slice(0, 16)}… · {(v.file_size_bytes / 1024).toFixed(1)} KB
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </DetailModal>
  );
}
