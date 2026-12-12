// Thin client for the JobRadar API (/api/v1). Same-origin cookies; every write sends the
// CSRF token from the jr_csrf cookie (__Host-jr_csrf in SaaS), as the server requires.

const BASE = "/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: { loc: string[]; message: string }[];
  constructor(status: number, code: string, message: string, details: { loc: string[]; message: string }[] = []) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|;\s*)(?:__Host-)?jr_csrf=([^;]+)/);
  return match?.[1] ? decodeURIComponent(match[1]) : "";
}

export type Query = Record<string, string | number | boolean | readonly (string | number)[] | null | undefined>;

export function toSearch(query: Query | undefined): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)));
    else params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

async function request<T>(method: string, path: string, body?: unknown, query?: Query, base = BASE): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const init: RequestInit = { method, headers, credentials: "same-origin" };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRF-Token"] = csrfToken();
    if (body !== undefined) init.body = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(base + path + toSearch(query), init);
  } catch {
    throw new ApiError(0, "network", "The server is not reachable. Is it running?");
  }
  const data: unknown = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string; details?: { loc: string[]; message: string }[] } }).error;
    throw new ApiError(res.status, err?.code ?? "error", err?.message ?? "Request failed.", err?.details ?? []);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>("GET", path, undefined, query),
  post: <T>(path: string, body?: unknown, query?: Query) => request<T>("POST", path, body, query),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),
};

/** The v2 API (/api/v2): new Jobs screens (M4.5). Same cookies and CSRF. */
export const v2 = {
  get: <T>(path: string, query?: Query) => request<T>("GET", path, undefined, query, "/api/v2"),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body, undefined, "/api/v2"),
  del: <T>(path: string) => request<T>("DELETE", path, undefined, undefined, "/api/v2"),
};

export const downloadUrl = (materialId: string) => `${BASE}/materials/${encodeURIComponent(materialId)}/download`;

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const first = err.details[0];
    return first ? `${err.message} ${first.loc.slice(1).join(".")}: ${first.message}` : err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong.";
}
