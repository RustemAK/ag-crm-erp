"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { CheckCircle2, ShieldCheck } from "lucide-react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

interface VerifyData {
  doc_number: string;
  doc_type: string;
  title: string;
  status: string;
  sha256_hash: string;
  signatures: {
    signer_type: string;
    cert_subject_cn: string;
    cert_iin: string | null;
    cert_bin: string | null;
    cert_serial_number: string;
    ocsp_status: string;
    signed_at: string;
  }[];
}

export default function PublicVerifyPage() {
  const params = useParams<{ hash: string }>();
  const [data, setData] = useState<VerifyData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/public/verify/${params.hash}`)
      .then(async (r) => {
        if (!r.ok) throw new Error("Документ не найден");
        return r.json();
      })
      .then(setData)
      .catch((e) => setError(e.message));
  }, [params.hash]);

  return (
    <div className="min-h-screen bg-slate-900 py-10 px-4 flex items-center justify-center">
      <div className="w-full max-w-2xl bg-white rounded-2xl shadow-xl p-6 space-y-5">
        <div className="flex items-center gap-2 text-emerald-700 font-bold text-sm">
          <ShieldCheck className="w-5 h-5" />
          <span>Проверка подлинности ЭЦП — ТОО «AG DISINFECTION SERVICES»</span>
        </div>

        {error && <div className="text-sm text-red-600">{error}</div>}
        {data && (
          <>
            <div>
              <div className="text-xs font-mono text-slate-400">{data.doc_number}</div>
              <h1 className="text-xl font-bold text-slate-900">{data.title}</h1>
              <div className="text-xs text-slate-500 mt-1 font-mono break-all">
                SHA-256: {data.sha256_hash}
              </div>
            </div>

            <div className="space-y-3">
              {data.signatures.map((s, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 space-y-1"
                >
                  <div className="flex items-center gap-2 font-semibold text-emerald-900 text-sm">
                    <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                    <span>{s.cert_subject_cn}</span>
                  </div>
                  <div className="text-xs text-slate-600">
                    БИН: {s.cert_bin || "—"} | ИИН: {s.cert_iin || "—"} | OCSP: {s.ocsp_status}
                  </div>
                  <div className="text-xs font-mono text-slate-500">
                    Серийный №: {s.cert_serial_number} | Подписан:{" "}
                    {new Date(s.signed_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
