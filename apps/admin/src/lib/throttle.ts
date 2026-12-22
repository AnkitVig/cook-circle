import 'server-only';

import { headers } from 'next/headers';

/**
 * Fixed-window throttle for auth attempts made through this server. Supabase sees every call
 * coming from the server's IP, so its per-IP limits can't tell visitors apart; this restores a
 * per-client and per-account limit in front of it.
 *
 * In-memory and per instance: good enough for one container and a backstop behind
 * Cloudflare's edge rate limits (D-031). Move to the API's Postgres limiter (D-033) when the
 * web tier scales out.
 */
const buckets = new Map<string, { count: number; resetAt: number }>();
const MAX_KEYS = 10_000;

export function hit(key: string, limit: number, windowMs: number): boolean {
  const now = Date.now();
  const bucket = buckets.get(key);
  if (!bucket || bucket.resetAt <= now) {
    if (buckets.size >= MAX_KEYS) {
      for (const [k, b] of buckets) if (b.resetAt <= now) buckets.delete(k);
      if (buckets.size >= MAX_KEYS) buckets.clear();
    }
    buckets.set(key, { count: 1, resetAt: now + windowMs });
    return true;
  }
  bucket.count += 1;
  return bucket.count <= limit;
}

/**
 * Client IP. Behind Cloudflare use CF-Connecting-IP; otherwise the first X-Forwarded-For hop
 * set by our own load balancer. Falls back to a shared key, which only makes limits stricter.
 */
export async function clientIp(): Promise<string> {
  const h = await headers();
  const ip =
    h.get('cf-connecting-ip') ?? h.get('x-forwarded-for')?.split(',')[0] ?? h.get('x-real-ip');
  return ip?.trim().slice(0, 64) || 'unknown';
}

const MIN = 60_000;

/** True when the attempt is allowed. All keys must pass. */
export async function allowAuthAttempt(kind: 'send' | 'verify' | 'totp', subject: string) {
  const ip = await clientIp();
  const limits =
    kind === 'send'
      ? [hit(`send:ip:${ip}`, 10, 15 * MIN), hit(`send:sub:${subject}`, 5, 15 * MIN)]
      : [hit(`${kind}:ip:${ip}`, 20, 15 * MIN), hit(`${kind}:sub:${subject}`, 5, 15 * MIN)];
  return limits.every(Boolean);
}
