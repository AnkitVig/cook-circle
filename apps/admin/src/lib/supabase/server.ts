import 'server-only';

import { createServerClient } from '@supabase/ssr';
import type { SupabaseClient } from '@supabase/supabase-js';
import { cookies } from 'next/headers';

import { supabaseConfig } from '@/lib/env';
import { cookieOptions, hardenCookie, type Realm } from '@/lib/supabase/config';

/**
 * Supabase client for Server Components and Server Actions. Returns null when auth is not
 * configured (D-091). Create one per request; never share across requests.
 */
export async function createSupabase(realm: Realm): Promise<SupabaseClient | null> {
  const config = supabaseConfig();
  if (!config) return null;
  const store = await cookies();
  return createServerClient(config.url, config.key, {
    cookieOptions: cookieOptions(realm),
    auth: { detectSessionInUrl: false },
    cookies: {
      getAll: () => store.getAll(),
      setAll(list) {
        try {
          for (const { name, value, options } of list) {
            store.set(name, value, hardenCookie(realm, options));
          }
        } catch {
          // Server Components cannot write cookies; the proxy refreshes sessions instead.
        }
      },
    },
  });
}

export type VerifiedSession = {
  accessToken: string;
  userId: string;
  email?: string;
  aal: string;
  /** Unix seconds of the most recent authentication (from the `amr` claim), if known. */
  authTime?: number;
};

function latestAuthTime(amr: unknown): number | undefined {
  if (!Array.isArray(amr)) return undefined;
  const times = amr
    .map((entry) => (entry as { timestamp?: unknown })?.timestamp)
    .filter((t): t is number => typeof t === 'number');
  return times.length ? Math.max(...times) : undefined;
}

/**
 * Verified session or null. Claims are verified (JWKS signature, expiry) with getClaims()
 * before the cookie's access token is trusted; the API verifies the token again.
 */
export async function verifiedSession(supabase: SupabaseClient): Promise<VerifiedSession | null> {
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims?.sub) return null;
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session || session.user.id !== data.claims.sub) return null;
  return {
    accessToken: session.access_token,
    userId: data.claims.sub,
    email: typeof data.claims.email === 'string' ? data.claims.email : undefined,
    aal: typeof data.claims.aal === 'string' ? data.claims.aal : 'aal1',
    authTime: latestAuthTime(data.claims.amr),
  };
}
