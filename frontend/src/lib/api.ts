"use client";

export const API_PREFIX = "/api";
const ACCESS_KEY = "omniai_access";
const REFRESH_KEY = "omniai_refresh";

export type ApiError = Error & {
  status?: number;
  data?: unknown;
};

type TokenResponse = {
  access?: string;
  refresh?: string;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function getErrorMessage(data: unknown, status: number): string {
  if (isRecord(data)) {
    if (typeof data.detail === "string") return data.detail;
    if (typeof data.message === "string") return data.message;
  }

  if (typeof data === "string" && data.length > 0) return data;
  return `Request failed (${status})`;
}

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(ACCESS_KEY);
}

export function saveTokens(access: string, refresh?: string): void {
  localStorage.setItem(ACCESS_KEY, access);
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh = localStorage.getItem(REFRESH_KEY);
  if (!refresh) return null;

  try {
    const response = await fetch(`${API_PREFIX}/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
      cache: "no-store",
    });

    if (!response.ok) {
      clearTokens();
      return null;
    }

    const data: unknown = await response.json();

    if (!isRecord(data) || typeof data.access !== "string") {
      clearTokens();
      return null;
    }

    const tokens = data as TokenResponse;
    saveTokens(tokens.access!, tokens.refresh || refresh);
    return tokens.access!;
  } catch {
    return null;
  }
}

export async function api<T = unknown>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const url = `${API_PREFIX}${path.startsWith("/") ? path : `/${path}`}`;
  const headers = new Headers(options.headers);

  const isFormData =
    typeof FormData !== "undefined" && options.body instanceof FormData;

  if (!isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const requestOptions: RequestInit = {
    ...options,
    headers,
    cache: "no-store",
  };

  let response = await fetch(url, requestOptions);

  if (response.status === 401 && !path.includes("/auth/")) {
    const refreshed = await refreshAccessToken();

    if (refreshed) {
      headers.set("Authorization", `Bearer ${refreshed}`);
      response = await fetch(url, { ...requestOptions, headers });
    }
  }

  const raw = await response.text();
  let data: unknown = null;

  try {
    data = raw ? JSON.parse(raw) : null;
  } catch {
    data = raw;
  }

  if (!response.ok) {
    const error = new Error(
      getErrorMessage(data, response.status),
    ) as ApiError;

    error.status = response.status;
    error.data = data;
    throw error;
  }

  return data as T;
}

export async function apiBlob(path: string): Promise<Blob> {
  let url = path;

  if (/^https?:\/\//i.test(path)) {
    const parsed = new URL(path);
    url = `${parsed.pathname}${parsed.search}`;
  }

  if (!url.startsWith("/")) {
    url = `${API_PREFIX}/${url}`;
  } else if (!url.startsWith(`${API_PREFIX}/`)) {
    url = `${API_PREFIX}${url}`;
  }

  const headers = new Headers();
  const token = getAccessToken();

  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response = await fetch(url, {
    method: "GET",
    headers,
    cache: "no-store",
  });

  if (response.status === 401 && !path.includes("/auth/")) {
    const refreshed = await refreshAccessToken();

    if (refreshed) {
      headers.set("Authorization", `Bearer ${refreshed}`);

      response = await fetch(url, {
        method: "GET",
        headers,
        cache: "no-store",
      });
    }
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;

    try {
      const data: unknown = await response.json();
      message = getErrorMessage(data, response.status);
    } catch {
      // Keep the default error message.
    }

    const error = new Error(message) as ApiError;
    error.status = response.status;
    throw error;
  }

  return response.blob();
}

export async function login(username: string, password: string) {
  const data = await api<{ access: string; refresh: string }>(
    "/auth/login/",
    {
      method: "POST",
      body: JSON.stringify({ username, password }),
    },
  );

  saveTokens(data.access, data.refresh);
  return data;
}

export async function register(payload: {
  username: string;
  email: string;
  display_name: string;
  password: string;
  password_confirm: string;
}) {
  return api<unknown>("/auth/register/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function logout(): Promise<void> {
  const refresh = localStorage.getItem(REFRESH_KEY);

  try {
    if (refresh) {
      await api<unknown>("/auth/logout/", {
        method: "POST",
        body: JSON.stringify({ refresh }),
      });
    }
  } finally {
    clearTokens();
  }
}

