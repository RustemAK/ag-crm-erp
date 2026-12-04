"use client";

import React, { useCallback, useEffect, useState } from "react";
import { FileCode2, Plus, Save, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DetailModal } from "@/components/DetailModal";
import { RichTemplateEditor } from "@/components/RichTemplateEditor";
import { apiFetch, apiFetchBlob, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface Template {
  id: string;
  code: string;
  doc_type: string;
  name: string;
  html_template: string;
  is_active: boolean;
  created_at: string;
  updated_at?: string;
}

const DOC_TYPES = [
  { code: "CONTRACT", label: "Договор (CONTRACT)" },
  { code: "ADDENDUM", label: "Доп. соглашение (ADDENDUM)" },
  { code: "AVR", label: "Акт выполненных работ (AVR)" },
  { code: "INVOICE", label: "Счёт на оплату (INVOICE)" },
  { code: "HR_ORDER", label: "Кадровый приказ (HR_ORDER)" },
  { code: "WAREHOUSE_WAYBILL", label: "Складская накладная (WAREHOUSE_WAYBILL)" },
  { code: "OTHER", label: "Прочий документ (OTHER)" },
];

const STARTER_HTML = `<html><head><style>
body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }
h1 { text-align: center; font-size: 13pt; }
</style></head><body>
<h1 align="center">ДОКУМЕНТ № {{ doc_number }}</h1>
<p align="center">Дата составления: <b>{{ issue_date }}</b></p>
<hr/>
<p><b>Исполнитель:</b> {{ company_name }} (БИН {{ company_bin }})</p>
<p><b>Заказчик:</b> {{ counterparty_name }} (БИН/ИИН {{ counterparty_bin }})</p>
<p><b>Предмет:</b> {{ title }}</p>
<p><b>Сумма:</b> {{ amount_kzt }} KZT</p>
</body></html>`;

export default function TemplatesPage() {
  const { t, hasPermission } = useAuth();
  const canRead = hasPermission("documents.templates.read");
  const canWrite = hasPermission("documents.templates.write");

  const [items, setItems] = useState<Template[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<Template | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [docType, setDocType] = useState("CONTRACT");
  const [isActive, setIsActive] = useState(true);
  const [htmlTemplate, setHtmlTemplate] = useState("");
  const [editorVersion, setEditorVersion] = useState(0);

  const [saving, setSaving] = useState(false);
  const [uploadingDocx, setUploadingDocx] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const [modalMsg, setModalMsg] = useState<string | null>(null);

  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  const clearPreview = useCallback(() => {
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
  }, []);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const load = useCallback(async () => {
    if (!canRead) return;
    setError(null);
    try {
      setItems(await apiFetch<Template[]>("/document-templates"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки шаблонов");
    }
  }, [canRead]);

  useEffect(() => {
    load();
  }, [load]);

  const runPreview = useCallback(
    async (htmlToRender: string, sampleTitle?: string) => {
      setPreviewLoading(true);
      setModalError(null);
      try {
        const blob = await apiFetchBlob("/document-templates/preview", {
          method: "POST",
          body: JSON.stringify({
            html_template: htmlToRender,
            title: sampleTitle || "Обработка объекта по договору",
            amount_kzt: "150000.00",
          }),
        });
        const nextUrl = URL.createObjectURL(blob);
        setPreviewUrl((prev) => {
          if (prev) URL.revokeObjectURL(prev);
          return nextUrl;
        });
      } catch (err) {
        setModalError(err instanceof ApiError ? err.message : "Ошибка предпросмотра PDF");
      } finally {
        setPreviewLoading(false);
      }
    },
    []
  );

  function openTemplate(tpl: Template) {
    clearPreview();
    setIsCreating(false);
    setSelected(tpl);
    setCode(tpl.code);
    setName(tpl.name);
    setDocType(tpl.doc_type);
    setIsActive(tpl.is_active);
    setHtmlTemplate(tpl.html_template);
    setEditorVersion((v) => v + 1);
    setModalError(null);
    setModalMsg(null);
    runPreview(tpl.html_template, tpl.name);
  }

  function openCreateModal() {
    clearPreview();
    setSelected(null);
    setIsCreating(true);
    setCode("");
    setName("");
    setDocType("CONTRACT");
    setIsActive(true);
    setHtmlTemplate(STARTER_HTML);
    setEditorVersion((v) => v + 1);
    setModalError(null);
    setModalMsg(null);
    runPreview(STARTER_HTML, "Новый шаблон документа");
  }

  async function convertDocxFile(file: File): Promise<{ suggested_name: string; html_template: string }> {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch<{ suggested_name: string; html_template: string }>(
      "/document-templates/convert-docx",
      {
        method: "POST",
        body: fd,
      }
    );
  }

  async function handleTopLevelDocxUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !canWrite) return;
    setError(null);
    setUploadingDocx(true);
    try {
      const converted = await convertDocxFile(file);
      clearPreview();
      setSelected(null);
      setIsCreating(true);
      setCode(`TPL_${Date.now().toString().slice(-6)}`);
      setName(converted.suggested_name);
      setDocType("CONTRACT");
      setIsActive(true);
      setHtmlTemplate(converted.html_template);
      setEditorVersion((v) => v + 1);
      setModalError(null);
      setModalMsg(`Файл «${file.name}» загружен. Проверьте предпросмотр и нажмите «Создать шаблон».`);
      await runPreview(converted.html_template, converted.suggested_name);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось импортировать .docx файл");
    } finally {
      setUploadingDocx(false);
    }
  }

  async function handleModalDocxImport(file: File) {
    if (!canWrite) return;
    setUploadingDocx(true);
    setModalError(null);
    setModalMsg(null);
    try {
      const converted = await convertDocxFile(file);
      setHtmlTemplate(converted.html_template);
      if (isCreating && !name.trim()) {
        setName(converted.suggested_name);
      }
      setEditorVersion((v) => v + 1);
      setModalMsg(`Содержимое загружено из файла «${file.name}». Нажмите «Сохранить», чтобы применить.`);
      await runPreview(converted.html_template, name || converted.suggested_name);
    } catch (err) {
      setModalError(err instanceof ApiError ? err.message : "Не удалось импортировать .docx файл");
    } finally {
      setUploadingDocx(false);
    }
  }

  function closeModal() {
    clearPreview();
    setSelected(null);
    setIsCreating(false);
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!canWrite) return;
    setSaving(true);
    setModalError(null);
    setModalMsg(null);
    try {
      if (isCreating) {
        const created = await apiFetch<Template>("/document-templates", {
          method: "POST",
          body: JSON.stringify({
            code: code.trim().toUpperCase(),
            doc_type: docType,
            name: name.trim(),
            html_template: htmlTemplate,
            is_active: isActive,
          }),
        });
        setIsCreating(false);
        setSelected(created);
        setModalMsg("Шаблон создан");
      } else if (selected) {
        const updated = await apiFetch<Template>(`/document-templates/${selected.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            doc_type: docType,
            name: name.trim(),
            html_template: htmlTemplate,
            is_active: isActive,
          }),
        });
        setSelected(updated);
        setModalMsg("Шаблон сохранён");
      }
      await load();
      await runPreview(htmlTemplate, name);
    } catch (err) {
      setModalError(err instanceof ApiError ? err.message : "Ошибка сохранения шаблона");
    } finally {
      setSaving(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">{t.nav.templates}</h1>
            <p className="text-xs text-slate-500 mt-0.5">
              Редактируйте текст в визуальном редакторе или загрузите готовый файл Word (.docx)
            </p>
          </div>
          {canWrite && (
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-2 rounded-lg bg-white border border-slate-300 hover:border-emerald-500 text-slate-800 px-4 py-2 text-sm font-medium cursor-pointer shadow-xs">
                <Upload className="w-4 h-4 text-emerald-600" />
                <span>{uploadingDocx ? "Загрузка..." : "Загрузить .docx"}</span>
                <input
                  type="file"
                  accept=".docx"
                  disabled={uploadingDocx}
                  onChange={handleTopLevelDocxUpload}
                  className="hidden"
                />
              </label>
              <button
                type="button"
                onClick={openCreateModal}
                className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
              >
                <Plus className="w-4 h-4" />
                <span>Создать шаблон</span>
              </button>
            </div>
          )}
        </div>

        {!canRead ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-800">
            У вашей учётной записи нет доступа к разделу шаблонов документов. Обратитесь к
            администратору.
          </div>
        ) : (
          <>
            {error && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                {error}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {items.map((tpl) => (
                <div
                  key={tpl.id}
                  onClick={() => openTemplate(tpl)}
                  className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm cursor-pointer hover:border-emerald-400 hover:shadow transition-all space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-mono text-emerald-700">
                      {tpl.code} ({tpl.doc_type})
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                        tpl.is_active
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {tpl.is_active ? "Активен" : "Отключён"}
                    </span>
                  </div>
                  <div className="font-semibold text-slate-900">{tpl.name}</div>
                  <div className="text-xs text-slate-500 flex items-center gap-1">
                    <FileCode2 className="w-3.5 h-3.5" />
                    <span>
                      {canWrite
                        ? "Открыть визуальный редактор / загрузить .docx"
                        : "Открыть предпросмотр PDF"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        <DetailModal
          open={Boolean(selected) || isCreating}
          onClose={closeModal}
          title={isCreating ? "Новый шаблон документа" : selected ? selected.name : "Шаблон"}
          subtitle={!isCreating && selected ? `Код шаблона: ${selected.code}` : undefined}
          badge={isCreating ? "NEW" : isActive ? "Активен" : "Отключён"}
          size="xl"
        >
          <form onSubmit={handleSave} className="space-y-4">
            {modalError && (
              <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            {modalMsg && (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
                {modalMsg}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              {isCreating && (
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Код (лат.)</label>
                  <input
                    required
                    placeholder="CONTRACT_VIP"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono uppercase"
                  />
                </div>
              )}
              <div className={isCreating ? "md:col-span-1" : "md:col-span-2"}>
                <label className="block text-xs font-medium text-slate-600 mb-1">Название</label>
                <input
                  required
                  disabled={!canWrite}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Тип документа</label>
                <select
                  disabled={!canWrite}
                  value={docType}
                  onChange={(e) => setDocType(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                >
                  {DOC_TYPES.map((dt) => (
                    <option key={dt.code} value={dt.code}>
                      {dt.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-end pb-2">
                <label className="flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={!canWrite}
                    checked={isActive}
                    onChange={(e) => setIsActive(e.target.checked)}
                  />
                  <span>Шаблон активен</span>
                </label>
              </div>
            </div>

            <RichTemplateEditor
              value={htmlTemplate}
              onChange={setHtmlTemplate}
              externalVersion={editorVersion}
              canWrite={canWrite}
              previewUrl={previewUrl}
              previewLoading={previewLoading}
              onRefreshPreview={() => runPreview(htmlTemplate, name)}
              onUploadDocx={handleModalDocxImport}
              uploadingDocx={uploadingDocx}
            />

            {canWrite && (
              <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
                <button
                  type="button"
                  onClick={closeModal}
                  className="rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 px-4 py-2 text-sm font-medium"
                >
                  Закрыть
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-sm font-medium"
                >
                  <Save className="w-4 h-4" />
                  <span>{isCreating ? "Создать шаблон" : "Сохранить изменения"}</span>
                </button>
              </div>
            )}
          </form>
        </DetailModal>
      </div>
    </AppShell>
  );
}
