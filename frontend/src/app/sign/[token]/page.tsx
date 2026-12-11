"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import QRCode from "qrcode";
import { CheckCircle2, Lock, QrCode, ShieldCheck } from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

interface PublicSignData {
  pin_required: boolean;
  document_id: string;
  doc_number: string;
  title: string;
  status: string;
  signer_name_hint: string | null;
  expected_bin_iin: string | null;
  sigex_doc_id: string | null;
  qr_payload_url: string | null;
  pdf_base64: string | null;
}

function base64ToPdfBlobUrl(b64: string): string {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const blob = new Blob([bytes], { type: "application/pdf" });
  return URL.createObjectURL(blob);
}

export default function PublicSignPage() {
  const params = useParams<{ token: string }>();
  const token = params.token;
  const [pin, setPin] = useState("");
  const [data, setData] = useState<PublicSignData | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null);
  const [signed, setSigned] = useState(false);
  const [verifyHash, setVerifyHash] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSignInfo = useCallback(async () => {
    setError(null);
    const res = await fetch(`${API_BASE}/public/sign/${token}`);
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(body.detail || `Ошибка ${res.status}`);
      return;
    }
    setData(await res.json());
  }, [token]);

  useEffect(() => {
    loadSignInfo();
  }, [loadSignInfo]);

  async function handleUnlock(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await fetch(`${API_BASE}/public/sign/${token}/unlock`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin_code: pin }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(body.detail || `Ошибка ${res.status}`);
      return;
    }
    setData(await res.json());
  }

  useEffect(() => {
    if (!data?.pdf_base64) {
      setPdfBlobUrl(null);
      return;
    }
    const url = base64ToPdfBlobUrl(data.pdf_base64);
    setPdfBlobUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [data?.pdf_base64]);

  useEffect(() => {
    if (!data?.qr_payload_url) {
      setQrDataUrl(null);
      return;
    }
    QRCode.toDataURL(data.qr_payload_url, { width: 220, margin: 1 })
      .then(setQrDataUrl)
      .catch(() => setQrDataUrl(null));
  }, [data?.qr_payload_url]);

  useEffect(() => {
    if (!data || data.pin_required || signed) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/public/sign/${token}/status`);
        if (!cancelled && res.ok) {
          const st = await res.json();
          if (st.signed) {
            setSigned(true);
            setVerifyHash(st.verify_hash);
            return;
          }
          if (st.error) {
            setError(st.error);
          }
        }
      } catch {
        // transient network error; retry on next tick
      }
      if (!cancelled) {
        timer = setTimeout(poll, 3000);
      }
    };

    timer = setTimeout(poll, 3000);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [data, signed, token]);

  return (
    <div className="min-h-screen bg-slate-900 py-10 px-4 flex items-center justify-center">
      <div className="w-full max-w-2xl bg-white rounded-2xl shadow-xl p-6 space-y-5">
        <div className="flex items-center gap-2 text-emerald-700 font-bold text-sm">
          <ShieldCheck className="w-5 h-5" />
          <span>Подписание документа ЭЦП РК — ТОО «AG DISINFECTION SERVICES»</span>
        </div>

        {error && (
          <div className="rounded-lg bg-red-50 border border-red-200 p-4 text-sm text-red-800">
            {error}
          </div>
        )}

        {data?.pin_required && !signed && (
          <form
            onSubmit={handleUnlock}
            className="rounded-xl bg-slate-50 border border-slate-200 p-5 space-y-3"
          >
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Lock className="w-4 h-4 text-emerald-600" />
              <span>Документ защищен PIN-кодом</span>
            </div>
            <p className="text-xs text-slate-600">
              {data.doc_number} — {data.title}
            </p>
            <div className="flex gap-2">
              <input
                type="password"
                required
                minLength={4}
                maxLength={8}
                value={pin}
                onChange={(e) => setPin(e.target.value)}
                placeholder="Введите PIN / 4 цифры БИН"
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
              >
                Открыть документ
              </button>
            </div>
          </form>
        )}

        {signed ? (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-6 text-center space-y-3">
            <CheckCircle2 className="w-12 h-12 text-emerald-600 mx-auto" />
            <h2 className="text-xl font-bold text-emerald-900">Документ подписан ЭЦП!</h2>
            {verifyHash && (
              <a
                href={`/verify/${verifyHash}`}
                className="inline-block rounded-lg bg-emerald-600 text-white px-4 py-2 text-sm font-medium"
              >
                Проверить подлинность и подписи
              </a>
            )}
          </div>
        ) : (
          data &&
          !data.pin_required && (
            <>
              <div>
                <div className="text-xs font-mono text-slate-400">{data.doc_number}</div>
                <h1 className="text-xl font-bold text-slate-900">{data.title}</h1>
                {data.expected_bin_iin && (
                  <p className="text-xs text-slate-500 mt-1">
                    Ожидаемый БИН/ИИН подписанта: {data.expected_bin_iin}
                  </p>
                )}
              </div>

              {pdfBlobUrl && (
                <iframe
                  title="PDF preview"
                  src={pdfBlobUrl}
                  className="w-full h-96 rounded-lg border border-slate-200"
                />
              )}

              {data.qr_payload_url &&
                /^(https:|egovmobile:|mgovsign:)/i.test(data.qr_payload_url.trim()) && (
                <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 flex flex-col sm:flex-row items-center justify-between gap-4">
                  <div className="space-y-2">
                    <div className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                      <QrCode className="w-4 h-4 text-emerald-600" />
                      <span>Подписать через eGov Mobile / Business</span>
                    </div>
                    <p className="text-xs text-slate-500">
                      Отсканируйте QR-код камерой телефона или откройте ссылку в приложении eGov Mobile.
                    </p>
                    <a
                      href={data.qr_payload_url.trim()}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-block rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
                    >
                      Открыть eGov Mobile
                    </a>
                  </div>
                  {qrDataUrl && (
                    <img
                      src={qrDataUrl}
                      alt="eGov Mobile QR"
                      className="w-40 h-40 rounded-lg border border-slate-200 bg-white p-2 shrink-0"
                    />
                  )}
                </div>
              )}
            </>
          )
        )}
      </div>
    </div>
  );
}
