/**
 * HTTP 410 for withdrawn recipes. App Router pages can't choose an arbitrary status code
 * (only 404 via notFound()), so the proxy asks the API whether /r/<slug> is withdrawn and, if
 * so, answers itself with a 410 and a short landing page. Results are cached in memory for a
 * minute per instance so the extra lookup stays cheap; on any failure the page renders as
 * usual (it handles 410 itself too, with a 200 status).
 */
import { apiBaseUrl } from '@/lib/env';

const RECIPE_PATH = /^\/r\/([a-z0-9_-]{2,80})$/;
const TTL_MS = 60_000;
const MAX = 2_000;
const seen = new Map<string, { gone: boolean; until: number }>();

export function recipeSlugFromPath(pathname: string): string | null {
  return RECIPE_PATH.exec(pathname)?.[1] ?? null;
}

export async function isWithdrawn(slug: string): Promise<boolean> {
  const now = Date.now();
  const hit = seen.get(slug);
  if (hit && hit.until > now) return hit.gone;
  let gone = false;
  try {
    const res = await fetch(`${apiBaseUrl()}/v1/recipes/${encodeURIComponent(slug)}`, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(2_000),
    });
    gone = res.status === 410;
    await res.body?.cancel();
  } catch {
    return false;
  }
  // Evict the oldest entries (Map keeps insertion order) rather than flushing everything.
  while (seen.size >= MAX) {
    const oldest = seen.keys().next().value;
    if (oldest === undefined) break;
    seen.delete(oldest);
  }
  seen.set(slug, { gone, until: now + TTL_MS });
  return gone;
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

/** Self-contained 410 page (no scripts); the style tag carries the request's CSP nonce. */
export function goneHtml(nonce: string): string {
  const n = escapeHtml(nonce);
  return `<!doctype html><html lang="en-CA"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><title>Recipe no longer available · CookCircle</title><style nonce="${n}">body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:#fff8f0;color:#2a1c12;line-height:1.55}main{max-width:34rem;margin:0 auto;padding:3rem 1rem}a{color:#a84a17}@media (prefers-color-scheme:dark){body{background:#16110d;color:#f8eee4}a{color:#f0883a}}</style></head><body><main><h1>This recipe is no longer available</h1><p>It was removed from CookCircle. If you saved it in the app, it may still appear in your history.</p><p><a href="/">Go to the CookCircle home page</a></p></main></body></html>`;
}
