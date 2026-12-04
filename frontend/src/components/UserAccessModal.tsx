"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Ban, Check, RotateCcw, Save, Shield } from "lucide-react";
import { DetailModal } from "@/components/DetailModal";
import { apiFetch, ApiError } from "@/lib/api";
import { AuthUser, useAuth } from "@/lib/auth-context";
import { Lang } from "@/lib/i18n";

export interface RoleWithPerms {
  id: string;
  code: string;
  name_ru: string;
  name_kk: string;
  description: string | null;
  permissions: string[];
}

export interface PermissionItem {
  id: string;
  code: string;
  module: string;
  description: string | null;
}

const MODULE_LABELS: Record<string, string> = {
  documents: "Документы, договоры, АВР и шаблоны",
  crm: "CRM (контрагенты, объекты, сделки, графики)",
  eds: "Электронная подпись (ЭЦП / внешние ссылки)",
  archive: "Цифровой архив",
  billing: "Счета на оплату и поступления",
  tasks: "Задачи и поручения",
  warehouse: "Склад, партии и закупки",
  hr: "Кадры / HR и бригады",
  dashboard: "Дашборд руководителя",
  auth: "Пользователи и роли",
  audit: "Журнал аудита",
  sync_1c: "Интеграция с 1С",
  admin: "Системные настройки",
};

const MODULE_ORDER = [
  "documents",
  "crm",
  "eds",
  "archive",
  "billing",
  "tasks",
  "warehouse",
  "hr",
  "dashboard",
  "auth",
  "audit",
  "sync_1c",
  "admin",
];

interface UserAccessModalProps {
  targetUser: AuthUser | null;
  roles: RoleWithPerms[];
  allPermissions: PermissionItem[];
  lang: Lang;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
}

export function UserAccessModal({
  targetUser,
  roles,
  allPermissions,
  lang,
  onClose,
  onChanged,
}: UserAccessModalProps) {
  const { user: currentUser, hasPermission, refreshMe } = useAuth();
  const canWrite = hasPermission("users.write");

  const [fullName, setFullName] = useState("");
  const [iin, setIin] = useState("");
  const [phone, setPhone] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [password, setPassword] = useState("");
  const [selectedRoles, setSelectedRoles] = useState<string[]>([]);
  const [overrides, setOverrides] = useState<Record<string, "ALLOW" | "DENY">>({});

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const loadedUserIdRef = useRef<string | null>(null);

  useEffect(() => {
    if (!targetUser) {
      loadedUserIdRef.current = null;
      return;
    }
    const isNewTarget = loadedUserIdRef.current !== targetUser.id;
    loadedUserIdRef.current = targetUser.id;
    setFullName(targetUser.full_name);
    setIin(targetUser.iin ?? "");
    setPhone(targetUser.phone ?? "");
    setIsActive(targetUser.is_active);
    setPassword("");
    setSelectedRoles(targetUser.roles);
    setOverrides({ ...(targetUser.permission_overrides ?? {}) });
    if (isNewTarget) {
      setError(null);
      setSuccessMsg(null);
    }
  }, [targetUser]);

  const roleInheritedPerms = useMemo(() => {
    const perms = new Set<string>();
    for (const r of roles) {
      if (selectedRoles.includes(r.code)) {
        for (const p of r.permissions ?? []) {
          perms.add(p);
        }
      }
    }
    return perms;
  }, [roles, selectedRoles]);

  const groupedPermissions = useMemo(() => {
    const map = new Map<string, PermissionItem[]>();
    for (const p of allPermissions) {
      const list = map.get(p.module) ?? [];
      list.push(p);
      map.set(p.module, list);
    }
    const keys = Array.from(map.keys()).sort((a, b) => {
      const ia = MODULE_ORDER.indexOf(a);
      const ib = MODULE_ORDER.indexOf(b);
      return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
    });
    return keys.map((mod) => ({
      module: mod,
      title: MODULE_LABELS[mod] || mod,
      items: map.get(mod) ?? [],
    }));
  }, [allPermissions]);

  function toggleRole(code: string) {
    if (!canWrite) return;
    setSelectedRoles((prev) =>
      prev.includes(code) ? prev.filter((r) => r !== code) : [...prev, code]
    );
  }

  function setPermMode(code: string, mode: "INHERIT" | "ALLOW" | "DENY") {
    if (!canWrite) return;
    setOverrides((prev) => {
      const next = { ...prev };
      if (mode === "INHERIT") {
        delete next[code];
      } else {
        next[code] = mode;
      }
      return next;
    });
  }

  function setModuleMode(items: PermissionItem[], mode: "INHERIT" | "ALLOW" | "DENY") {
    if (!canWrite) return;
    setOverrides((prev) => {
      const next = { ...prev };
      for (const item of items) {
        if (mode === "INHERIT") {
          delete next[item.code];
        } else {
          next[item.code] = mode;
        }
      }
      return next;
    });
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!targetUser || !canWrite || selectedRoles.length === 0) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const userBody: Record<string, unknown> = {
        full_name: fullName.trim(),
        iin: iin.trim() || null,
        phone: phone.trim() || null,
        is_active: isActive,
        role_codes: selectedRoles,
      };
      if (password.trim()) {
        userBody.password = password.trim();
      }
      await apiFetch(`/users/${targetUser.id}`, {
        method: "PATCH",
        body: JSON.stringify(userBody),
      });

      const overridesList = Object.entries(overrides).map(([permission_code, effect]) => ({
        permission_code,
        effect,
      }));
      await apiFetch(`/users/${targetUser.id}/permissions`, {
        method: "PUT",
        body: JSON.stringify({ overrides: overridesList }),
      });

      setPassword("");
      setSuccessMsg("Профиль и модульные права доступа сохранены");
      await Promise.resolve(onChanged());
      if (currentUser && targetUser.id === currentUser.id) {
        await refreshMe();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка сохранения прав пользователя");
    } finally {
      setSaving(false);
    }
  }

  const effectiveCount = useMemo(() => {
    let count = 0;
    for (const p of allPermissions) {
      const ov = overrides[p.code];
      const allowed = ov === "ALLOW" || (ov !== "DENY" && roleInheritedPerms.has(p.code));
      if (allowed) count += 1;
    }
    return count;
  }, [allPermissions, overrides, roleInheritedPerms]);

  return (
    <DetailModal
      open={Boolean(targetUser)}
      onClose={onClose}
      title={targetUser ? targetUser.full_name : "Пользователь"}
      subtitle={targetUser ? `${targetUser.email} • Активно прав: ${effectiveCount}` : undefined}
      badge={isActive ? "Активен" : "Отключён"}
      size="xl"
    >
      {targetUser && (
        <form onSubmit={handleSave} className="space-y-6">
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

          <div className="border border-slate-200 rounded-xl p-4 space-y-4">
            <h4 className="text-sm font-semibold text-slate-800">Профиль и базовые роли</h4>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">ФИО</label>
                <input
                  required
                  disabled={!canWrite}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">ИИН</label>
                <input
                  maxLength={12}
                  disabled={!canWrite}
                  value={iin}
                  onChange={(e) => setIin(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Телефон</label>
                <input
                  disabled={!canWrite}
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Новый пароль (необяз.)
                </label>
                <input
                  type="password"
                  minLength={8}
                  disabled={!canWrite}
                  placeholder="Оставьте пустым"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-50"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-xs font-medium text-slate-600 mb-1.5">Назначенные роли</div>
                <div className="flex flex-wrap gap-2">
                  {roles.map((r) => {
                    const checked = selectedRoles.includes(r.code);
                    return (
                      <button
                        key={r.id}
                        type="button"
                        disabled={!canWrite}
                        onClick={() => toggleRole(r.code)}
                        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                          checked
                            ? "bg-emerald-600 border-emerald-600 text-white"
                            : "bg-slate-50 border-slate-300 text-slate-700"
                        }`}
                      >
                        <Shield className="w-3.5 h-3.5" />
                        {lang === "kk" ? r.name_kk : r.name_ru}
                      </button>
                    );
                  })}
                </div>
              </div>

              <label className="flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer pt-4">
                <input
                  type="checkbox"
                  disabled={!canWrite}
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                />
                <span>Учётная запись активна</span>
              </label>
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="text-sm font-semibold text-slate-800">
                  Помодульные права доступа
                </h4>
                <p className="text-xs text-slate-500">
                  Точная настройка поверх ролей: можно разрешить отдельный модуль/действие или явно
                  запретить (например, скрыть шаблоны документов)
                </p>
              </div>
            </div>

            <div className="space-y-3">
              {groupedPermissions.map((group) => (
                <div
                  key={group.module}
                  className="border border-slate-200 rounded-xl overflow-hidden bg-white"
                >
                  <div className="bg-slate-50 border-b border-slate-200 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wide text-slate-700">
                      {group.title}
                    </span>
                    {canWrite && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setModuleMode(group.items, "ALLOW")}
                          className="px-2 py-1 rounded bg-emerald-50 hover:bg-emerald-100 text-emerald-700 text-[11px] font-medium"
                        >
                          Разрешить модуль
                        </button>
                        <button
                          type="button"
                          onClick={() => setModuleMode(group.items, "INHERIT")}
                          className="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] font-medium"
                        >
                          По роли
                        </button>
                        <button
                          type="button"
                          onClick={() => setModuleMode(group.items, "DENY")}
                          className="px-2 py-1 rounded bg-red-50 hover:bg-red-100 text-red-700 text-[11px] font-medium"
                        >
                          Запретить модуль
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="divide-y divide-slate-100">
                    {group.items.map((perm) => {
                      const fromRole = roleInheritedPerms.has(perm.code);
                      const override = overrides[perm.code];
                      const effectiveAllowed =
                        override === "ALLOW" || (override !== "DENY" && fromRole);

                      return (
                        <div
                          key={perm.id}
                          className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs"
                        >
                          <div className="min-w-[240px] flex-1">
                            <div className="flex items-center gap-2">
                              <span className="font-medium text-slate-900">
                                {perm.description || perm.code}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                                  effectiveAllowed
                                    ? "bg-emerald-100 text-emerald-800"
                                    : "bg-slate-100 text-slate-500"
                                }`}
                              >
                                {effectiveAllowed ? "Доступ есть" : "Нет доступа"}
                              </span>
                            </div>
                            <div className="font-mono text-[11px] text-slate-400 mt-0.5">
                              {perm.code} • По роли: {fromRole ? "разрешено" : "нет"}
                            </div>
                          </div>

                          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                            <button
                              type="button"
                              disabled={!canWrite}
                              onClick={() => setPermMode(perm.code, "ALLOW")}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
                                override === "ALLOW"
                                  ? "bg-emerald-600 text-white shadow-sm"
                                  : "text-slate-600 hover:text-slate-900"
                              }`}
                            >
                              <Check className="w-3 h-3" /> Разрешить
                            </button>
                            <button
                              type="button"
                              disabled={!canWrite}
                              onClick={() => setPermMode(perm.code, "INHERIT")}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
                                !override
                                  ? "bg-white text-slate-900 shadow-sm border border-slate-200"
                                  : "text-slate-600 hover:text-slate-900"
                              }`}
                            >
                              <RotateCcw className="w-3 h-3" /> По роли
                            </button>
                            <button
                              type="button"
                              disabled={!canWrite}
                              onClick={() => setPermMode(perm.code, "DENY")}
                              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
                                override === "DENY"
                                  ? "bg-red-600 text-white shadow-sm"
                                  : "text-slate-600 hover:text-slate-900"
                              }`}
                            >
                              <Ban className="w-3 h-3" /> Запретить
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {canWrite && (
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 px-4 py-2 text-sm font-medium"
              >
                Закрыть
              </button>
              <button
                type="submit"
                disabled={saving || selectedRoles.length === 0}
                className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-4 py-2 text-sm font-medium"
              >
                <Save className="w-4 h-4" />
                <span>Сохранить доступы</span>
              </button>
            </div>
          )}
        </form>
      )}
    </DetailModal>
  );
}
