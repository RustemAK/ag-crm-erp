"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch, isPublicRoute, setAccessToken, setUnauthorizedHandler, tryRefreshToken } from "./api";
import { Dictionary, Lang, dictionaries } from "./i18n";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  iin: string | null;
  phone: string | null;
  telegram_linked: boolean;
  telegram_username: string | null;
  preferred_lang: Lang;
  is_active: boolean;
  roles: string[];
  permissions: string[];
  permission_overrides?: Record<string, "ALLOW" | "DENY">;
  last_login_at: string | null;
  created_at: string;
}

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  lang: Lang;
  t: Dictionary;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  switchLang: (lang: Lang) => Promise<void>;
  hasPermission: (perm: string) => boolean;
  hasAnyPermission: (perms: string[]) => boolean;
  refreshMe: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [lang, setLang] = useState<Lang>("ru");

  const refreshMe = useCallback(async () => {
    const me = await apiFetch<AuthUser>("/auth/me");
    setUser(me);
    setLang(me.preferred_lang || "ru");
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAccessToken(null);
      setUser(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.lang = lang;
    }
  }, [lang]);

  useEffect(() => {
    let mounted = true;
    if (typeof window !== "undefined" && isPublicRoute(window.location.pathname)) {
      setLoading(false);
      return () => {
        mounted = false;
      };
    }
    (async () => {
      try {
        const ok = await tryRefreshToken();
        if (ok && mounted) {
          const me = await apiFetch<AuthUser>("/auth/me");
          if (mounted) {
            setUser(me);
            setLang(me.preferred_lang || "ru");
          }
        }
      } catch {
        if (mounted) setUser(null);
      } finally {
        if (mounted) setLoading(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const data = await apiFetch<{ access_token: string; user: AuthUser }>(
      "/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      false
    );
    setAccessToken(data.access_token);
    setUser(data.user);
    setLang(data.user.preferred_lang || "ru");
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" }, false);
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  const switchLang = useCallback(
    async (nextLang: Lang) => {
      setLang(nextLang);
      if (user) {
        try {
          const updated = await apiFetch<AuthUser>("/auth/me/preferences", {
            method: "PATCH",
            body: JSON.stringify({ preferred_lang: nextLang }),
          });
          setUser(updated);
        } catch {
          // keep UI language locally if API fails
        }
      }
    },
    [user]
  );

  const hasPermission = useCallback(
    (perm: string) => Boolean(user?.permissions.includes(perm)),
    [user]
  );

  const hasAnyPermission = useCallback(
    (perms: string[]) => Boolean(user && perms.some((p) => user.permissions.includes(p))),
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        lang,
        t: dictionaries[lang],
        login,
        logout,
        switchLang,
        hasPermission,
        hasAnyPermission,
        refreshMe,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
