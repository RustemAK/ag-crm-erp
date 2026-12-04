const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

let accessTokenMemory: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;
let unauthorizedHandler: (() => void) | null = null;
let redirectingToLogin = false;

export function setAccessToken(token: string | null) {
  accessTokenMemory = token;
  if (token) {
    redirectingToLogin = false;
  }
}

export function getAccessToken(): string | null {
  return accessTokenMemory;
}

export function setUnauthorizedHandler(handler: (() => void) | null) {
  unauthorizedHandler = handler;
}

function redirectToLoginAndSuspend(): Promise<never> {
  setAccessToken(null);
  unauthorizedHandler?.();
  if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    if (!redirectingToLogin) {
      redirectingToLogin = true;
      window.location.replace("/login");
    }
    return new Promise<never>(() => {});
  }
  return Promise.reject(new ApiError(401, "Требуется авторизация"));
}

function isAuthLifecyclePath(path: string): boolean {
  return path === "/auth/login" || path === "/auth/refresh" || path === "/auth/logout";
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (accessTokenMemory) {
    headers.set("Authorization", `Bearer ${accessTokenMemory}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && retryOnUnauthorized && !isAuthLifecyclePath(path)) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      return apiFetch<T>(path, options, false);
    }
  }

  if (res.status === 401 && !isAuthLifecyclePath(path)) {
    return await redirectToLoginAndSuspend();
  }

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore non-json body
    }
    throw new ApiError(res.status, message);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export async function apiFetchBlob(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<Blob> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (accessTokenMemory) {
    headers.set("Authorization", `Bearer ${accessTokenMemory}`);
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });
  if (res.status === 401 && retryOnUnauthorized && !isAuthLifecyclePath(path)) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      return apiFetchBlob(path, options, false);
    }
  }
  if (res.status === 401 && !isAuthLifecyclePath(path)) {
    return await redirectToLoginAndSuspend();
  }
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore non-json body
    }
    throw new ApiError(res.status, message);
  }
  return await res.blob();
}

export async function tryRefreshToken(): Promise<boolean> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  refreshInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        setAccessToken(null);
        return false;
      }
      const data = await res.json();
      setAccessToken(data.access_token);
      return true;
    } catch {
      setAccessToken(null);
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}
