"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Shield, SlidersHorizontal } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  PermissionItem,
  RoleWithPerms,
  UserAccessModal,
} from "@/components/UserAccessModal";
import { apiFetch, ApiError } from "@/lib/api";
import { AuthUser, useAuth } from "@/lib/auth-context";

export default function AdminUsersPage() {
  const { t, lang, hasPermission } = useAuth();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [roles, setRoles] = useState<RoleWithPerms[]>([]);
  const [allPermissions, setAllPermissions] = useState<PermissionItem[]>([]);
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [iin, setIin] = useState("");
  const [phone, setPhone] = useState("");
  const [selectedRoles, setSelectedRoles] = useState<string[]>(["MANAGER"]);
  const [submitting, setSubmitting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [usersResp, rolesResp, permsResp] = await Promise.all([
        apiFetch<{ items: AuthUser[]; total: number }>("/users"),
        apiFetch<RoleWithPerms[]>("/roles"),
        apiFetch<PermissionItem[]>("/permissions"),
      ]);
      setUsers(usersResp.items);
      setRoles(rolesResp);
      setAllPermissions(permsResp);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка загрузки");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  function toggleRole(code: string) {
    setSelectedRoles((prev) =>
      prev.includes(code) ? prev.filter((r) => r !== code) : [...prev, code]
    );
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (selectedRoles.length === 0) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiFetch<AuthUser>("/users", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          full_name: fullName,
          iin: iin || null,
          phone: phone || null,
          preferred_lang: lang,
          role_codes: selectedRoles,
        }),
      });
      setShowCreate(false);
      setEmail("");
      setPassword("");
      setFullName("");
      setIin("");
      setPhone("");
      setSelectedRoles(["MANAGER"]);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка создания пользователя");
    } finally {
      setSubmitting(false);
    }
  }

  async function toggleActive(u: AuthUser) {
    try {
      await apiFetch(`/users/${u.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !u.is_active }),
      });
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка обновления");
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-900">{t.usersPage.title}</h1>
          {hasPermission("users.write") && (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium"
            >
              <Plus className="w-4 h-4" />
              <span>{t.usersPage.addUser}</span>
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
            className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  {t.usersPage.fullName}
                </label>
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  {t.email}
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  {t.password}
                </label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  {t.usersPage.iin}
                </label>
                <input
                  maxLength={12}
                  value={iin}
                  onChange={(e) => setIin(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  {t.usersPage.phone}
                </label>
                <input
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <div className="text-xs font-medium text-slate-600 mb-2">
                {t.usersPage.roles}
              </div>
              <div className="flex flex-wrap gap-2">
                {roles.map((r) => {
                  const checked = selectedRoles.includes(r.code);
                  return (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => toggleRole(r.code)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                        checked
                          ? "bg-emerald-600 border-emerald-600 text-white"
                          : "bg-slate-50 border-slate-300 text-slate-700"
                      }`}
                    >
                      {lang === "kk" ? r.name_kk : r.name_ru} ({r.code})
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex gap-2">
              <button
                type="submit"
                disabled={submitting || selectedRoles.length === 0}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-sm font-medium disabled:opacity-50"
              >
                {t.usersPage.save}
              </button>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 px-4 py-2 text-sm font-medium"
              >
                {t.usersPage.cancel}
              </button>
            </div>
          </form>
        )}

        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Загрузка...</div>
          ) : (
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">{t.usersPage.fullName}</th>
                  <th className="px-4 py-3">{t.email}</th>
                  <th className="px-4 py-3">{t.usersPage.iin}</th>
                  <th className="px-4 py-3">{t.usersPage.roles}</th>
                  <th className="px-4 py-3">Доступы</th>
                  <th className="px-4 py-3">{t.usersPage.status}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => {
                  const ovEntries = Object.values(u.permission_overrides ?? {});
                  const allowCount = ovEntries.filter((v) => v === "ALLOW").length;
                  const denyCount = ovEntries.filter((v) => v === "DENY").length;
                  return (
                    <tr
                      key={u.id}
                      onClick={() => setSelectedUserId(u.id)}
                      className="hover:bg-emerald-50/40 cursor-pointer transition-colors"
                    >
                      <td className="px-4 py-3 font-medium text-slate-900">{u.full_name}</td>
                      <td className="px-4 py-3 text-slate-600">{u.email}</td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-500">
                        {u.iin || "—"}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          {u.roles.map((r) => (
                            <span
                              key={r}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-xs font-medium"
                            >
                              <Shield className="w-3 h-3 text-emerald-600" />
                              {r}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <span className="inline-flex items-center gap-1.5 text-slate-600">
                          <SlidersHorizontal className="w-3.5 h-3.5 text-slate-400" />
                          <span>{u.permissions.length} прав</span>
                          {allowCount > 0 && (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-semibold">
                              +{allowCount}
                            </span>
                          )}
                          {denyCount > 0 && (
                            <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-700 font-semibold">
                              -{denyCount}
                            </span>
                          )}
                        </span>
                      </td>
                      <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          disabled={!hasPermission("users.write")}
                          onClick={() => toggleActive(u)}
                          className={`px-2.5 py-1 rounded-full text-xs font-medium ${
                            u.is_active
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-red-50 text-red-700"
                          }`}
                        >
                          {u.is_active ? t.usersPage.active : t.usersPage.inactive}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        <UserAccessModal
          targetUser={users.find((u) => u.id === selectedUserId) ?? null}
          roles={roles}
          allPermissions={allPermissions}
          lang={lang}
          onClose={() => setSelectedUserId(null)}
          onChanged={loadData}
        />
      </div>
    </AppShell>
  );
}
