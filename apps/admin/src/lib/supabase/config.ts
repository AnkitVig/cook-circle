import type { CookieOptions } from '@supabase/ssr';

import { isProduction } from '@/lib/env';

/**
 * Two independent cookie sessions on one origin (BFF pattern):
 * - `staff` for /admin/** (MFA-gated operations console),
 * - `account` for /account/** (public self-service deletion).
 * Scoping each cookie to its path means a staff session never rides along on public pages
 * and vice versa. Cookies are httpOnly, so client JS never sees an access or refresh token.
 */
export type Realm = 'staff' | 'account';

const REALMS: Record<Realm, { name: string; path: string }> = {
  staff: { name: 'cc-staff', path: '/admin' },
  account: { name: 'cc-account', path: '/account' },
};

export function realmForPath(pathname: string): Realm | null {
  if (pathname === '/admin' || pathname.startsWith('/admin/')) return 'staff';
  if (pathname === '/account' || pathname.startsWith('/account/')) return 'account';
  return null;
}

export function cookieOptions(realm: Realm): CookieOptions & { name: string } {
  return {
    name: REALMS[realm].name,
    path: REALMS[realm].path,
    httpOnly: true,
    secure: isProduction,
    sameSite: 'lax',
  };
}

/** Options forced onto every cookie Supabase writes, whatever it asks for. */
export function hardenCookie(realm: Realm, options: CookieOptions): CookieOptions {
  const { path, httpOnly, secure, sameSite } = cookieOptions(realm);
  const hardened: CookieOptions = { ...options, path, httpOnly, secure, sameSite };
  // The public deletion session lasts only as long as the browser session (shared computers);
  // removals (maxAge 0) still go through. Staff keep Supabase's lifetime.
  if (realm === 'account' && options.maxAge !== 0) {
    delete hardened.maxAge;
    delete hardened.expires;
  }
  return hardened;
}
