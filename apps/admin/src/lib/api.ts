import 'server-only';

import { apiBaseUrl } from '@/lib/env';

/** RFC 9457 problem details as returned by the CookCircle API. */
export type Problem = {
  status: number;
  title: string;
  code?: string;
  detail?: string;
  /** Field errors from a 422 (paths and messages only; the API never echoes values). */
  errors?: { loc: string; msg: string }[];
  /** Publish-gate extras on 409 `publish_blocked`. */
  blockers?: string[];
};

export type ApiResult<T> = { ok: true; status: number; data: T } | { ok: false; problem: Problem };

export type ApiInit = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** Omit for anonymous public reads. */
  token?: string;
  body?: unknown;
  /** Required by the API on admin POSTs (constitution V); generated per form submission. */
  idempotencyKey?: string;
  /** Next fetch cache hint for anonymous public reads; authenticated calls are never cached. */
  revalidate?: number;
  /** Cache tags for anonymous reads, so staff writes can invalidate them (revalidateTag). */
  tags?: string[];
};

const TIMEOUT_MS = 10_000;

function parseErrors(value: unknown): Problem['errors'] {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 20).map((e) => {
    const entry = e as { loc?: unknown; msg?: unknown };
    const loc = Array.isArray(entry.loc) ? entry.loc.filter((p) => p !== 'body').join('.') : '';
    return { loc, msg: typeof entry.msg === 'string' ? entry.msg : 'Invalid value' };
  });
}

/**
 * Server-side call to the FastAPI service, with the caller's bearer token when given. The
 * token never leaves the server. Error bodies are reduced to a few known fields so nothing
 * else from the API response reaches a client component. Nothing here logs tokens or payloads.
 */
export async function apiRequest<T>(path: string, init: ApiInit = {}): Promise<ApiResult<T>> {
  let res: Response;
  const cacheable =
    !init.token && init.revalidate !== undefined && (init.method ?? 'GET') === 'GET';
  try {
    res = await fetch(`${apiBaseUrl()}${path}`, {
      method: init.method ?? 'GET',
      headers: {
        ...(init.token ? { Authorization: `Bearer ${init.token}` } : {}),
        Accept: 'application/json, application/problem+json',
        ...(init.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...(init.idempotencyKey ? { 'Idempotency-Key': init.idempotencyKey } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      ...(cacheable
        ? { next: { revalidate: init.revalidate, tags: init.tags } }
        : { cache: 'no-store' as const }),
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
      errors: parseErrors(body.errors),
      blockers: Array.isArray(body.blockers)
        ? body.blockers.filter((b): b is string => typeof b === 'string')
        : undefined,
    },
  };
}

/** Encodes one path segment (switch keys, ids, slugs) so input can't change the route. */
export function seg(value: string): string {
  return encodeURIComponent(value);
}

/** Builds a query string, skipping empty values. */
export function query(params: Record<string, string | number | boolean | undefined | null>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}
