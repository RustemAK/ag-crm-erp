"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  Bold,
  Code2,
  Eye,
  Heading1,
  Heading2,
  Italic,
  List,
  Minus,
  Pilcrow,
  Table2,
  Underline,
  Upload,
} from "lucide-react";

const DEFAULT_HTML_WRAPPER_START = `<html><head><style>
body { font-family: Arial, sans-serif; font-size: 10pt; color: #1e293b; }
h1 { text-align: center; font-size: 14pt; }
h2 { font-size: 11.5pt; color: #065f46; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; }
th, td { border: 1px solid #cbd5e1; padding: 6px; text-align: left; }
th { background-color: #ecfdf5; }
</style></head><body>\n`;

const DEFAULT_HTML_WRAPPER_END = "\n</body></html>";

export function extractBodyHtml(fullHtml: string): string {
  const match = fullHtml.match(/<body[^>]*>([\s\S]*?)<\/body>/i);
  if (match) {
    return match[1].trim();
  }
  return fullHtml
    .replace(/<!DOCTYPE[^>]*>/gi, "")
    .replace(/<html[^>]*>|<\/html>/gi, "")
    .replace(/<head>[\s\S]*?<\/head>/gi, "")
    .trim();
}

export function sanitizeTemplateHtml(html: string): string {
  if (typeof window === "undefined" || typeof DOMParser === "undefined") {
    return html;
  }
  const parser = new DOMParser();
  const doc = parser.parseFromString(html, "text/html");
  const forbiddenTags = [
    "script",
    "iframe",
    "object",
    "embed",
    "applet",
    "link",
    "meta",
    "base",
    "form",
    "svg",
    "math",
  ];
  for (const tag of forbiddenTags) {
    doc.body.querySelectorAll(tag).forEach((el) => el.remove());
  }
  doc.body.querySelectorAll("*").forEach((el) => {
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      const val = attr.value.trim().toLowerCase().replace(/[\s\u0000-\u001f]+/g, "");
      if (name.startsWith("on") || name === "srcdoc") {
        el.removeAttribute(attr.name);
        continue;
      }
      if (
        (name === "href" || name === "src" || name === "action" || name === "formaction" || name === "xlink:href") &&
        (val.startsWith("javascript:") || val.startsWith("vbscript:") || val.startsWith("data:text/html"))
      ) {
        el.removeAttribute(attr.name);
      }
    }
  });
  return doc.body.innerHTML;
}

export function mergeBodyIntoFullHtml(fullHtml: string, bodyHtml: string): string {
  if (/<body[^>]*>[\s\S]*<\/body>/i.test(fullHtml)) {
    return fullHtml.replace(
      /(<body[^>]*>)[\s\S]*?(<\/body>)/i,
      (_match, open: string, close: string) => `${open}\n${bodyHtml}\n${close}`
    );
  }
  return `${DEFAULT_HTML_WRAPPER_START}${bodyHtml}${DEFAULT_HTML_WRAPPER_END}`;
}

const PLACEHOLDERS = [
  { token: "{{ doc_number }}", label: "Номер" },
  { token: "{{ issue_date }}", label: "Дата" },
  { token: "{{ title }}", label: "Предмет / название" },
  { token: "{{ amount_kzt }}", label: "Сумма (KZT)" },
  { token: "{{ company_name }}", label: "Наша компания" },
  { token: "{{ company_bin }}", label: "Наш БИН" },
  { token: "{{ counterparty_name }}", label: "Контрагент" },
  { token: "{{ counterparty_bin }}", label: "БИН/ИИН контрагента" },
  { token: "{{ counterparty_address }}", label: "Адрес контрагента" },
  { token: "{{ counterparty_bank }}", label: "Банк" },
  { token: "{{ counterparty_bik }}", label: "БИК" },
  { token: "{{ counterparty_iik }}", label: "ИИК" },
  { token: "{{ valid_from }}", label: "Действует с" },
  { token: "{{ valid_until }}", label: "Действует по" },
];

interface RichTemplateEditorProps {
  value: string;
  onChange: (nextFullHtml: string) => void;
  externalVersion: number;
  canWrite: boolean;
  previewUrl: string | null;
  previewLoading: boolean;
  onRefreshPreview: () => void;
  onUploadDocx: (file: File) => Promise<void>;
  uploadingDocx: boolean;
}

export function RichTemplateEditor({
  value,
  onChange,
  externalVersion,
  canWrite,
  previewUrl,
  previewLoading,
  onRefreshPreview,
  onUploadDocx,
  uploadingDocx,
}: RichTemplateEditorProps) {
  const [mode, setMode] = useState<"visual" | "html">("visual");
  const editorRef = useRef<HTMLDivElement | null>(null);
  const codeRef = useRef<HTMLTextAreaElement | null>(null);

  // Sync sanitized HTML into contentEditable only on template open, docx import, or tab switch
  useEffect(() => {
    if (mode !== "visual" || !editorRef.current) return;
    editorRef.current.innerHTML = sanitizeTemplateHtml(extractBodyHtml(value));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalVersion, mode]);

  function handleVisualInput() {
    if (!editorRef.current) return;
    onChange(mergeBodyIntoFullHtml(value, editorRef.current.innerHTML));
  }

  function execFormat(command: string, val?: string) {
    if (!canWrite || mode !== "visual" || !editorRef.current) return;
    editorRef.current.focus();
    document.execCommand(command, false, val);
    handleVisualInput();
  }

  function insertTable() {
    const tableHtml =
      '<table><tr><th>Параметр</th><th>Значение</th></tr><tr><td>Показатель 1</td><td>{{ title }}</td></tr><tr><td>Стоимость (KZT)</td><td><b>{{ amount_kzt }}</b></td></tr></table><p><br/></p>';
    execFormat("insertHTML", tableHtml);
  }

  function insertPlaceholder(token: string) {
    if (!canWrite) return;
    if (mode === "visual" && editorRef.current) {
      editorRef.current.focus();
      document.execCommand("insertText", false, token);
      handleVisualInput();
      return;
    }
    const el = codeRef.current;
    if (!el) {
      onChange(value + token);
      return;
    }
    const start = el.selectionStart ?? value.length;
    const end = el.selectionEnd ?? value.length;
    const next = value.slice(0, start) + token + value.slice(end);
    onChange(next);
    setTimeout(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    }, 0);
  }

  return (
    <div className="space-y-3">
      {canWrite && (
        <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-medium text-slate-600">
              Вставить автоподстановку в текст документа:
            </span>
            <label className="inline-flex items-center gap-1.5 rounded-lg bg-white border border-slate-300 hover:border-emerald-500 px-3 py-1.5 text-xs font-medium text-slate-700 cursor-pointer shadow-xs">
              <Upload className="w-3.5 h-3.5 text-emerald-600" />
              <span>{uploadingDocx ? "Конвертация .docx..." : "Загрузить из Word (.docx)"}</span>
              <input
                type="file"
                accept=".docx"
                disabled={uploadingDocx}
                className="hidden"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) await onUploadDocx(file);
                }}
              />
            </label>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {PLACEHOLDERS.map((ph) => (
              <button
                key={ph.token}
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => insertPlaceholder(ph.token)}
                title={ph.token}
                className="px-2 py-1 rounded bg-white border border-slate-300 hover:border-emerald-500 hover:text-emerald-700 text-[11px] font-medium text-slate-700 transition-colors"
              >
                + {ph.label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="space-y-2 flex flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5">
              <button
                type="button"
                onClick={() => setMode("visual")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium transition ${
                  mode === "visual"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Pilcrow className="w-3.5 h-3.5" /> Визуальный редактор
              </button>
              <button
                type="button"
                onClick={() => setMode("html")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium transition ${
                  mode === "html"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Code2 className="w-3.5 h-3.5" /> HTML-код
              </button>
            </div>

            <button
              type="button"
              disabled={previewLoading}
              onClick={onRefreshPreview}
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white px-3 py-1.5 text-xs font-medium"
            >
              <Eye className="w-3.5 h-3.5" />
              <span>{previewLoading ? "Рендеринг..." : "Обновить PDF-превью"}</span>
            </button>
          </div>

          {mode === "visual" ? (
            <div className="border border-slate-300 rounded-xl overflow-hidden bg-white flex flex-col h-[460px]">
              {canWrite && (
                <div className="flex flex-wrap items-center gap-1 px-2.5 py-2 bg-slate-50 border-b border-slate-200">
                  <button
                    type="button"
                    title="Крупный заголовок"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("formatBlock", "H1")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Heading1 className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="Подзаголовок раздела"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("formatBlock", "H2")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Heading2 className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="Обычный абзац"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("formatBlock", "P")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Pilcrow className="w-4 h-4" />
                  </button>
                  <span className="w-px h-5 bg-slate-300 mx-1" />
                  <button
                    type="button"
                    title="Жирный"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("bold")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Bold className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="Курсив"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("italic")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Italic className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="Подчёркнутый"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("underline")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Underline className="w-4 h-4" />
                  </button>
                  <span className="w-px h-5 bg-slate-300 mx-1" />
                  <button
                    type="button"
                    title="По левому краю"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("justifyLeft")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <AlignLeft className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="По центру"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("justifyCenter")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <AlignCenter className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="По правому краю"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("justifyRight")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <AlignRight className="w-4 h-4" />
                  </button>
                  <span className="w-px h-5 bg-slate-300 mx-1" />
                  <button
                    type="button"
                    title="Список"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("insertUnorderedList")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <List className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="Разделительная линия"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => execFormat("insertHorizontalRule")}
                    className="p-1.5 rounded hover:bg-slate-200 text-slate-700"
                  >
                    <Minus className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    title="Вставить таблицу"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={insertTable}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded hover:bg-slate-200 text-slate-700 text-xs font-medium"
                  >
                    <Table2 className="w-4 h-4" /> Таблица
                  </button>
                </div>
              )}

              <div
                ref={editorRef}
                contentEditable={canWrite}
                suppressContentEditableWarning
                onInput={handleVisualInput}
                className="flex-1 overflow-y-auto p-5 text-sm text-slate-800 focus:outline-none [&_h1]:text-base [&_h1]:font-bold [&_h1]:my-2 [&_h2]:text-sm [&_h2]:font-bold [&_h2]:text-emerald-800 [&_h2]:mt-3 [&_h2]:mb-1 [&_p]:my-1.5 [&_ul]:list-disc [&_ul]:pl-5 [&_li]:my-0.5 [&_hr]:my-3 [&_hr]:border-slate-300 [&_table]:w-full [&_table]:border-collapse [&_table]:my-2 [&_th]:border [&_th]:border-slate-300 [&_th]:bg-emerald-50 [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_th]:text-xs [&_td]:border [&_td]:border-slate-300 [&_td]:px-2 [&_td]:py-1 [&_td]:text-xs"
              />
            </div>
          ) : (
            <textarea
              ref={codeRef}
              rows={20}
              required
              disabled={!canWrite}
              value={value}
              onChange={(e) => onChange(e.target.value)}
              className="w-full h-[460px] rounded-xl border border-slate-300 px-3 py-2 text-xs font-mono leading-relaxed disabled:bg-slate-50"
            />
          )}
        </div>

        <div className="space-y-2 flex flex-col">
          <div className="text-xs font-semibold text-slate-700 h-7 flex items-center">
            Предпросмотр итогового PDF
          </div>
          <div className="border border-slate-200 rounded-xl overflow-hidden bg-slate-100 h-[460px]">
            {previewUrl ? (
              <iframe
                title="Предпросмотр PDF шаблона"
                src={previewUrl}
                className="w-full h-full"
              />
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-slate-500">
                Нажмите «Обновить PDF-превью»
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
