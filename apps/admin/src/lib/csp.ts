/**
 * Content Security Policy with a per-request nonce (Next 16 CSP guide). Next.js reads the
 * nonce from the request's CSP header and applies it to its own scripts, so every page must
 * render dynamically (the root layout reads request headers for that reason).
 */
export function buildCsp(nonce: string, opts: { supabaseUrl?: string; dev: boolean }): string {
  const connect = ["'self'", opts.supabaseUrl].filter(Boolean).join(' ');
  const directives = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${opts.dev ? " 'unsafe-eval'" : ''}`,
    // Dev tooling injects inline styles; production styles are external files plus nonce'd tags.
    `style-src 'self' ${opts.dev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    // data: is needed for the TOTP enrolment QR code (an SVG data URI from Supabase).
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src ${connect}${opts.dev ? ' ws: wss:' : ''}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "frame-src 'none'",
    "manifest-src 'self'",
    "worker-src 'self'",
  ];
  if (!opts.dev) directives.push('upgrade-insecure-requests');
  return directives.join('; ');
}

export function newNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}
