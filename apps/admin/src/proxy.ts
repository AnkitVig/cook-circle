import { createServerClient } from '@supabase/ssr';
import { NextResponse, type NextRequest } from 'next/server';

import { buildCsp, newNonce } from '@/lib/csp';
import { supabaseConfig } from '@/lib/env';
import { goneHtml, isWithdrawn, recipeSlugFromPath } from '@/lib/gone';
import { cookieOptions, hardenCookie, realmForPath, type Realm } from '@/lib/supabase/config';

const PUBLIC_ADMIN_PATHS = new Set(['/admin/sign-in']);
const MFA_PATH = '/admin/mfa';

/**
 * Runs before every page:
 * 1. Per-request CSP nonce (Next reads it from the request's CSP header).
 * 2. Supabase session refresh for /admin/** and /account/** so rotated tokens are written back
 *    as httpOnly cookies (Server Components cannot set cookies).
 * 3. First-line gate for /admin/**: no session → sign-in; aal1 → MFA. Pages and actions
 *    re-verify on their own (lib/staff.ts); this is defence in depth, not the only check.
 */
export async function proxy(request: NextRequest) {
  const nonce = newNonce();
  const config = supabaseConfig();
  const csp = buildCsp(nonce, {
    supabaseUrl: config?.url,
    dev: process.env.NODE_ENV === 'development',
  });

  const forwarded = () => {
    const headers = new Headers(request.headers);
    headers.set('x-nonce', nonce);
    headers.set('content-security-policy', csp);
    return headers;
  };

  let response = NextResponse.next({ request: { headers: forwarded() } });
  const { pathname } = request.nextUrl;
  const realm = realmForPath(pathname);

  // 4. Withdrawn public recipes answer 410 Gone (lib/gone.ts explains why this lives here).
  const slug = request.method === 'GET' ? recipeSlugFromPath(pathname) : null;
  if (slug && (await isWithdrawn(slug))) {
    return new NextResponse(goneHtml(nonce), {
      status: 410,
      headers: {
        'Content-Type': 'text/html; charset=utf-8',
        'Content-Security-Policy': csp,
        'Cache-Control': 'public, max-age=300',
      },
    });
  }

  if (realm && config) {
    response = await refreshAndGate(request, realm, config, forwarded, response);
  } else if (realm === 'staff' && !PUBLIC_ADMIN_PATHS.has(pathname)) {
    // Auth not configured: nothing under /admin is reachable except the sign-in explainer.
    response = NextResponse.redirect(new URL('/admin/sign-in', request.url));
  }

  response.headers.set('Content-Security-Policy', csp);
  if (realm) {
    response.headers.set('Cache-Control', 'private, no-store, max-age=0');
    response.headers.set('X-Robots-Tag', 'noindex, nofollow');
  }
  return response;
}

async function refreshAndGate(
  request: NextRequest,
  realm: Realm,
  config: { url: string; key: string },
  forwarded: () => Headers,
  initial: NextResponse,
): Promise<NextResponse> {
  let response = initial;
  const supabase = createServerClient(config.url, config.key, {
    cookieOptions: cookieOptions(realm),
    auth: { detectSessionInUrl: false },
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll(list, headers) {
        for (const { name, value } of list) request.cookies.set(name, value);
        response = NextResponse.next({ request: { headers: forwarded() } });
        for (const { name, value, options } of list) {
          response.cookies.set(name, value, hardenCookie(realm, options));
        }
        for (const [key, value] of Object.entries(headers)) response.headers.set(key, value);
      },
    },
  });

  // getClaims verifies the JWT (and refreshes an expired session via setAll).
  const { data } = await supabase.auth.getClaims();
  const claims = data?.claims;

  if (realm !== 'staff') return response;

  const { pathname } = request.nextUrl;
  let target: string | null = null;
  if (!claims && !PUBLIC_ADMIN_PATHS.has(pathname)) target = '/admin/sign-in';
  else if (
    claims &&
    claims.aal !== 'aal2' &&
    pathname !== MFA_PATH &&
    !PUBLIC_ADMIN_PATHS.has(pathname)
  )
    target = MFA_PATH;
  if (!target) return response;

  const redirect = NextResponse.redirect(new URL(target, request.url));
  for (const cookie of response.cookies.getAll()) redirect.cookies.set(cookie);
  return redirect;
}

export const config = {
  matcher: [
    // Everything except build assets and the favicon (they need no CSP and no session).
    '/((?!_next/static|_next/image|favicon.ico).*)',
  ],
};
