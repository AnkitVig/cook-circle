/**
 * Configuration from the environment (D-091). Every integration is optional:
 * when a value is missing the feature disables itself instead of crashing.
 *
 * Only NEXT_PUBLIC_* values may reach client bundles, and those are publishable by design
 * (the Supabase publishable key, store URLs). Nothing here is a secret.
 */

function clean(value: string | undefined): string | undefined {
  const v = value?.trim();
  return v ? v : undefined;
}

function httpUrl(value: string | undefined): string | undefined {
  const v = clean(value);
  if (!v) return undefined;
  try {
    const url = new URL(v);
    return url.protocol === 'https:' || url.protocol === 'http:'
      ? url.toString().replace(/\/$/, '')
      : undefined;
  } catch {
    return undefined;
  }
}

export const isProduction = process.env.NODE_ENV === 'production';

export function supabaseConfig(): { url: string; key: string } | null {
  const url = httpUrl(process.env.NEXT_PUBLIC_SUPABASE_URL);
  const key = clean(process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY);
  return url && key ? { url, key } : null;
}

export function apiBaseUrl(): string {
  return httpUrl(process.env.API_BASE_URL) ?? 'http://127.0.0.1:8000';
}

export function storeLinks(): { appStore?: string; playStore?: string } {
  return {
    appStore: httpUrl(process.env.NEXT_PUBLIC_APP_STORE_URL),
    playStore: httpUrl(process.env.NEXT_PUBLIC_PLAY_STORE_URL),
  };
}

export const MOBILE_APP_ID = 'app.cookcircle.mobile';

/** Apple Team IDs are 10 upper-case alphanumerics. */
export function appleTeamId(): string | undefined {
  const v = clean(process.env.APPLE_TEAM_ID);
  return v && /^[A-Z0-9]{10}$/.test(v) ? v : undefined;
}

/** SHA-256 signing-certificate fingerprints, colon-separated hex pairs. */
export function androidFingerprints(): string[] {
  const raw = clean(process.env.ANDROID_SHA256_CERT_FINGERPRINTS);
  if (!raw) return [];
  return raw
    .split(',')
    .map((f) => f.trim().toUpperCase())
    .filter((f) => /^([0-9A-F]{2}:){31}[0-9A-F]{2}$/.test(f));
}

/**
 * Canonical public origin for absolute URLs (canonical links, sitemap, Open Graph). Read at
 * request time (server only). Placeholder domain per D-031.
 */
export function siteUrl(): string {
  return httpUrl(process.env.SITE_URL) ?? 'https://cookcircle.app';
}

export function contactEmail(): string {
  return clean(process.env.NEXT_PUBLIC_CONTACT_EMAIL) ?? 'privacy@cookcircle.app';
}
