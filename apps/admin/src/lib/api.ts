import 'server-only';

import { apiBaseUrl } from '@/lib/env';

/** RFC 9457 problem details as returned by the CookCircle API. */
export type Problem = {
  status: number;
  title: string;
  code?: string;
  detail?: string;
};

export type ApiResult<T> = { ok: true; status: number; data: T } | { ok: false; problem: Problem };

type RequestInit = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  token: string;
  body?: unknown;
};

const TIMEOUT_MS = 10_000;

/**
 * Server-side call to the FastAPI service with the caller's bearer token. The token never
 * leaves the server. Error bodies are reduced to title/code/detail so nothing else from the
 * API response reaches a client component. Nothing here logs tokens or payloads.
 */
export async function apiRequest<T>(path: string, init: RequestInit): Promise<ApiResult<T>> {
  let res: Response;
  try {
    res = await fetch(`${apiBaseUrl()}${path}`, {
      method: init.method ?? 'GET',
      headers: {
        Authorization: `Bearer ${init.token}`,
        Accept: 'application/json, application/problem+json',
        ...(init.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return {
      ok: false,
      problem: {
        status: 503,
        code: 'api_unreachable',
        title: "The CookCircle API isn't reachable right now",
      },
    };
  }

  if (res.ok) {
    if (res.status === 204) return { ok: true, status: 204, data: undefined as T };
    try {
      return { ok: true, status: res.status, data: (await res.json()) as T };
    } catch {
      return {
        ok: false,
        problem: {
          status: 502,
          code: 'bad_response',
          title: 'The API sent an unreadable response',
        },
      };
    }
  }

  let body: Record<string, unknown> = {};
  try {
    body = (await res.json()) as Record<string, unknown>;
  } catch {
    // Non-JSON error (e.g. a proxy page); fall through to a generic title.
  }
  return {
    ok: false,
    problem: {
      status: res.status,
      title: typeof body.title === 'string' ? body.title : `Request failed (${res.status})`,
      code: typeof body.code === 'string' ? body.code : undefined,
      detail: typeof body.detail === 'string' ? body.detail : undefined,
    },
  };
}

/** Encodes one path segment (switch keys, ids) so input can't change the route. */
export function seg(value: string): string {
  return encodeURIComponent(value);
}
