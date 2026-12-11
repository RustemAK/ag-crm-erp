const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

let accessTokenMemory: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;
let unauthorizedHandler: (() => void) | null = null;
let redirectingToLogin = false;
let sessionEpoch = 0;

export function setAccessToken(token: string | null) {
  if (!token) {
    sessionEpoch += 1;
  }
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

export function isPublicRoute(pathname: string): boolean {
  return (
    pathname.startsWith("/login") ||
    pathname.startsWith("/sign/") ||
    pathname.startsWith("/verify/")
  );
}

function handleUnauthorized(): never {
  setAccessToken(null);
  unauthorizedHandler?.();
  if (typeof window !== "undefined" && !isPublicRoute(window.location.pathname)) {
    if (!redirectingToLogin) {
      redirectingToLogin = true;
      window.location.replace("/login");
    }
  }
  throw new ApiError(401, "Требуется авторизация");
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

async function fetchWithAuth(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<Response> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const tokenBeforeRequest = accessTokenMemory;
  if (tokenBeforeRequest) {
    headers.set("Authorization", `Bearer ${tokenBeforeRequest}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && retryOnUnauthorized && !isAuthLifecyclePath(path)) {
    if (accessTokenMemory && accessTokenMemory !== tokenBeforeRequest) {
      return fetchWithAuth(path, options, false);
    }
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      return fetchWithAuth(path, options, false);
    }
  }

  if (res.status === 401 && !isAuthLifecyclePath(path)) {
    handleUnauthorized();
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

  return res;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<T> {
  const res = await fetchWithAuth(path, options, retryOnUnauthorized);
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
  const res = await fetchWithAuth(path, options, retryOnUnauthorized);
  return await res.blob();
}

export async function tryRefreshToken(): Promise<boolean> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  const epochAtStart = sessionEpoch;
  refreshInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        if (sessionEpoch === epochAtStart) {
          setAccessToken(null);
        }
        return false;
      }
      const data = await res.json();
      if (typeof data?.access_token !== "string" || !data.access_token) {
        return false;
      }
      if (sessionEpoch !== epochAtStart) {
        return false;
      }
      setAccessToken(data.access_token);
      return true;
    } catch {
      if (sessionEpoch === epochAtStart) {
        setAccessToken(null);
      }
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}
