/**
 * Tiny ``fetch`` wrapper.
 *
 * Centralizes JSON parsing + error shaping so individual API modules
 * can stay one-liners. Throws an ``ApiError`` carrying the status
 * code so React Query's ``isError`` branches can inspect it.
 *
 * We intentionally do NOT add an auth header — the backend has no
 * auth layer yet (Phase 9 open work). When auth lands, this is the
 * one place to plug a token.
 */

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, body: unknown, message?: string) {
    super(message ?? `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

export interface RequestOptions extends RequestInit {
  /** When set, the request times out after this many ms. */
  timeoutMs?: number;
}

export async function apiFetch<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { timeoutMs, ...init } = options;
  const ctrl = new AbortController();
  const timer = timeoutMs
    ? setTimeout(() => ctrl.abort(), timeoutMs)
    : undefined;

  const res = await fetch(path, {
    ...init,
    signal: init.signal ?? ctrl.signal,
    headers: {
      Accept: "application/json",
      ...(init.body && !init.headers
        ? { "Content-Type": "application/json" }
        : {}),
      ...init.headers,
    },
  }).finally(() => {
    if (timer) clearTimeout(timer);
  });

  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      // not JSON — keep null
    }
    throw new ApiError(res.status, body, `HTTP ${res.status} on ${path}`);
  }

  // 204 / empty body → return undefined-as-T (callers should type accordingly).
  if (res.status === 204 || res.headers.get("content-length") === "0") {
    return undefined as T;
  }
  return (await res.json()) as T;
}
