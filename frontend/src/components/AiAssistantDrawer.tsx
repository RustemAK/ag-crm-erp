"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Bot,
  Loader2,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { Lang } from "@/lib/i18n";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolsUsed?: string[];
}

interface AssistantApiResponse {
  session_id: string;
  reply: string;
  lang: Lang;
  ai_enabled: boolean;
  tools_used: string[];
  available_tools: string[];
}

const TOOL_LABELS: Record<Lang, Record<string, string>> = {
  ru: {
    get_expiring_contracts: "Договоры",
    get_overdue_receivables: "Дебиторка",
    get_warehouse_low_stock: "Склад FEFO",
  },
  kk: {
    get_expiring_contracts: "Шарттар",
    get_overdue_receivables: "Дебиторлық берешек",
    get_warehouse_low_stock: "Қойма FEFO",
  },
};

const QUICK_PROMPTS: Record<
  Lang,
  { id: string; label: string; prompt: string; perm: string }[]
> = {
  ru: [
    {
      id: "contracts",
      label: "Истекающие договоры",
      prompt: "Покажи договоры, срок действия которых истекает в ближайшие 30 дней.",
      perm: "documents.read",
    },
    {
      id: "receivables",
      label: "Дебиторка",
      prompt: "Покажи просроченную дебиторскую задолженность и общую сумму долга.",
      perm: "billing.read",
    },
    {
      id: "fefo",
      label: "Остатки FEFO",
      prompt: "Проверь препараты с низким остатком и ближайшим сроком годности по FEFO.",
      perm: "warehouse.read",
    },
  ],
  kk: [
    {
      id: "contracts",
      label: "Мерзімі бітетін шарттар",
      prompt: "Алдағы 30 күнде мерзімі бітетін шарттарды көрсет.",
      perm: "documents.read",
    },
    {
      id: "receivables",
      label: "Дебиторлық берешек",
      prompt: "Мерзімі өткен дебиторлық берешекті және жалпы қарыз сомасын көрсет.",
      perm: "billing.read",
    },
    {
      id: "fefo",
      label: "FEFO қалдықтары",
      prompt: "Қалдығы аз препараттар мен FEFO бойынша жарамдылық мерзімі жақындаған партияларды тексер.",
      perm: "warehouse.read",
    },
  ],
};

const UI_COPY: Record<
  Lang,
  {
    buttonLabel: string;
    title: string;
    subtitle: string;
    emptyTitle: string;
    emptyHint: string;
    placeholder: string;
    thinking: string;
    resetTitle: string;
    fallbackError: string;
  }
> = {
  ru: {
    buttonLabel: "ИИ-ассистент",
    title: "ИИ-ассистент CRM",
    subtitle: "Вопросы по договорам, дебиторке и остаткам FEFO с учётом ваших прав",
    emptyTitle: "Спросите об актуальных показателях",
    emptyHint: "Выберите быстрый запрос ниже или введите свой вопрос.",
    placeholder: "Введите запрос...",
    thinking: "Анализирую данные CRM...",
    resetTitle: "Очистить историю",
    fallbackError: "Не удалось получить ответ от ИИ-ассистента",
  },
  kk: {
    buttonLabel: "ЖИ-көмекші",
    title: "CRM ЖИ-көмекшісі",
    subtitle: "Құқықтарыңызға сәйкес шарттар, дебиторлық берешек және FEFO қалдықтары",
    emptyTitle: "Ағымдағы көрсеткіштер туралы сұраңыз",
    emptyHint: "Төмендегі жылдам сұрауды таңдаңыз немесе сұрағыңызды жазыңыз.",
    placeholder: "Сұрауды енгізіңіз...",
    thinking: "CRM деректерін талдаудамын...",
    resetTitle: "Тарихты тазарту",
    fallbackError: "ЖИ-көмекшіден жауап алу мүмкін болмады",
  },
};

export function AiAssistantDrawer() {
  const { user, loading: authLoading, lang, hasPermission } = useAuth();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const userId = user?.id ?? null;
  const sessionSlug = "drawer";
  const copy = UI_COPY[lang] || UI_COPY.ru;
  const quickPrompts = (QUICK_PROMPTS[lang] || QUICK_PROMPTS.ru).filter((qp) =>
    hasPermission(qp.perm)
  );

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setMessages([]);
    setInput("");
    setError(null);
    setSending(false);
    if (!userId) {
      setOpen(false);
    }
    return () => {
      abortRef.current?.abort();
    };
  }, [userId]);

  useEffect(() => {
    if (!open) return;
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending, open]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  if (authLoading || !userId) {
    return null;
  }

  async function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending || !userId) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      role: "user",
      content: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setError(null);
    setSending(true);

    try {
      const resp = await apiFetch<AssistantApiResponse>("/ai/assistant", {
        method: "POST",
        signal: controller.signal,
        body: JSON.stringify({
          message: trimmed,
          session_id: sessionSlug,
          lang,
        }),
      });
      if (controller.signal.aborted) return;
      const assistantMsg: ChatMessage = {
        id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role: "assistant",
        content: resp.reply,
        toolsUsed: resp.tools_used,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      if (controller.signal.aborted) return;
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : copy.fallbackError;
      setError(msg || copy.fallbackError);
    } finally {
      if (!controller.signal.aborted) {
        setSending(false);
      }
    }
  }

  async function handleReset() {
    if (!userId || sending) return;
    setError(null);
    try {
      await apiFetch("/ai/reset", {
        method: "POST",
        body: JSON.stringify({ session_id: sessionSlug }),
      });
      setMessages([]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : copy.fallbackError);
    }
  }

  function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    void sendMessage(input);
  }

  return (
    <>
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label={copy.buttonLabel}
          className="fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-3 text-sm font-medium shadow-lg transition-all"
        >
          <Bot className="w-5 h-5" />
          <span>{copy.buttonLabel}</span>
        </button>
      )}

      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]">
          <div
            className="flex-1"
            onClick={() => setOpen(false)}
            aria-hidden="true"
          />
          <aside className="w-full max-w-md bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col">
            <div className="px-4 py-3.5 border-b border-slate-200 flex items-start justify-between gap-2 bg-slate-50">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <Bot className="w-5 h-5 text-emerald-600 shrink-0" />
                  <h2 className="text-sm font-semibold text-slate-900 truncate">
                    {copy.title}
                  </h2>
                  <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-semibold uppercase">
                    {lang}
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 mt-0.5">{copy.subtitle}</p>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={() => void handleReset()}
                  disabled={sending}
                  title={copy.resetTitle}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/70 disabled:opacity-50"
                >
                  <RotateCcw className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Закрыть"
                  className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/70"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="px-4 py-2.5 border-b border-slate-200 bg-white flex flex-wrap gap-1.5">
              {quickPrompts.map((qp) => (
                <button
                  key={qp.id}
                  type="button"
                  disabled={sending}
                  onClick={() => void sendMessage(qp.prompt)}
                  className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50/70 hover:bg-emerald-100 text-emerald-800 px-2.5 py-1 text-xs font-medium disabled:opacity-50 transition-colors"
                >
                  <Sparkles className="w-3 h-3" />
                  <span>{qp.label}</span>
                </button>
              ))}
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-slate-50/60">
              {messages.length === 0 && !sending && (
                <div className="rounded-xl border border-dashed border-slate-300 bg-white p-5 text-center space-y-1.5 mt-4">
                  <Bot className="w-7 h-7 text-emerald-600 mx-auto" />
                  <div className="text-sm font-medium text-slate-800">
                    {copy.emptyTitle}
                  </div>
                  <div className="text-xs text-slate-500">{copy.emptyHint}</div>
                </div>
              )}

              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap ${
                      m.role === "user"
                        ? "bg-emerald-600 text-white rounded-br-sm"
                        : "bg-white border border-slate-200 text-slate-800 rounded-bl-sm shadow-xs"
                    }`}
                  >
                    <div>{m.content}</div>
                    {m.role === "assistant" && m.toolsUsed && m.toolsUsed.length > 0 && (
                      <div className="mt-2 pt-1.5 border-t border-slate-100 flex flex-wrap gap-1">
                        {m.toolsUsed.map((toolName) => (
                          <span
                            key={toolName}
                            className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10px] font-medium"
                          >
                            {TOOL_LABELS[lang]?.[toolName] || toolName}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {sending && (
                <div className="flex justify-start">
                  <div className="inline-flex items-center gap-2 rounded-2xl rounded-bl-sm bg-white border border-slate-200 px-3.5 py-2.5 text-xs text-slate-600 shadow-xs">
                    <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-600" />
                    <span>{copy.thinking}</span>
                  </div>
                </div>
              )}
              <div ref={endRef} />
            </div>

            {error && (
              <div className="mx-4 my-2 rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700 flex items-start justify-between gap-2">
                <div className="flex items-start gap-1.5">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setError(null)}
                  className="text-red-500 hover:text-red-700 shrink-0"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            <form
              onSubmit={handleFormSubmit}
              className="p-3 border-t border-slate-200 bg-white flex items-center gap-2"
            >
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending}
                placeholder={copy.placeholder}
                className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:border-emerald-500 disabled:bg-slate-50"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                aria-label="Отправить"
                className="inline-flex items-center justify-center rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white p-2.5 transition-colors"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>
          </aside>
        </div>
      )}
    </>
  );
}
