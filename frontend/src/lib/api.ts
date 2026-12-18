export const API_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ??
  "http://localhost:8000/api/v1";

const ACCESS_KEY = "karyawan.access_token";
const REFRESH_KEY = "karyawan.refresh_token";

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(status: number, message: string, code = "api_error", details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export const tokenStore = {
  access(): string | null {
    if (typeof window === "undefined") return null;
    return window.localStorage.getItem(ACCESS_KEY);
  },
  refresh(): string | null {
    if (typeof window === "undefined") return null;
    return window.localStorage.getItem(REFRESH_KEY);
  },
  set(access: string, refresh?: string) {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(ACCESS_KEY, access);
    if (refresh) window.localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear() {
    if (typeof window === "undefined") return;
    window.localStorage.removeItem(ACCESS_KEY);
    window.localStorage.removeItem(REFRESH_KEY);
  },
};

let refreshInFlight: Promise<boolean> | null = null;

async function refreshTokens(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  const refreshToken = tokenStore.refresh();
  if (!refreshToken) return false;

  refreshInFlight = (async () => {
    try {
      const response = await fetch(`${API_URL}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) return false;
      const data = (await response.json()) as {
        access_token: string;
        refresh_token: string;
      };
      tokenStore.set(data.access_token, data.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

function redirectToLogin() {
  if (typeof window === "undefined") return;
  tokenStore.clear();
  if (!window.location.pathname.startsWith("/login")) {
    window.location.replace("/login");
  }
}

async function parseError(response: Response): Promise<ApiError> {
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    // Non-JSON error payload.
  }
  const body = payload as
    | { error?: { code?: string; message?: string; details?: unknown }; detail?: string }
    | null;
  const message =
    body?.error?.message ??
    body?.detail ??
    `Request failed with status ${response.status}`;
  return new ApiError(
    response.status,
    message,
    body?.error?.code ?? `http_${response.status}`,
    body?.error?.details,
  );
}

async function request<T>(
  path: string,
  init: RequestInit,
  defaultJson: boolean,
  retryOn401: boolean,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (defaultJson && !headers.has("Content-Type") && init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const access = tokenStore.access();
  if (access) headers.set("Authorization", `Bearer ${access}`);

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the API. Is the backend running?", "network_error");
  }

  if (response.status === 401 && retryOn401) {
    const refreshed = await refreshTokens();
    if (refreshed) {
      return request<T>(path, init, defaultJson, false);
    }
    redirectToLogin();
  }

  if (!response.ok) {
    throw await parseError(response);
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

export async function api<T>(
  path: string,
  options: RequestInit & { retryOn401?: boolean } = {},
): Promise<T> {
  const { retryOn401 = true, ...init } = options;
  return request<T>(path, init, true, retryOn401);
}

/** POSTs a raw binary body (for example an MP4 clip) with the same auth and error handling as `api`. */
export function postBinary<T>(path: string, body: Blob, contentType: string) {
  return request<T>(
    path,
    { method: "POST", body, headers: { "Content-Type": contentType } },
    false,
    true,
  );
}

export function get<T>(path: string) {
  return api<T>(path, { method: "GET" });
}

export function post<T>(path: string, body?: unknown) {
  return api<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function put<T>(path: string, body: unknown) {
  return api<T>(path, { method: "PUT", body: JSON.stringify(body) });
}

export function patch<T>(path: string, body: unknown) {
  return api<T>(path, { method: "PATCH", body: JSON.stringify(body) });
}

export function del<T = void>(path: string) {
  return api<T>(path, { method: "DELETE" });
}
