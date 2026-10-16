import 'server-only';

import { redirect } from 'next/navigation';
import { cache } from 'react';

import { apiRequest, type ApiResult, type Problem } from '@/lib/api';
import { createSupabase, verifiedSession, type VerifiedSession } from '@/lib/supabase/server';

export const STAFF_ROLES = [
  'editor',
  'nutrition_reviewer',
  'support',
  'trust_safety',
  'admin',
] as const;
export type StaffRole = (typeof STAFF_ROLES)[number];

/**
 * The verified, MFA-complete staff session, or a redirect. Called by every admin page AND
 * every admin server action: the proxy is a first line, never the only check.
 */
export const requireStaffSession = cache(async (): Promise<VerifiedSession> => {
  const supabase = await createSupabase('staff');
  if (!supabase) redirect('/admin/sign-in');
  const session = await verifiedSession(supabase);
  if (!session) redirect('/admin/sign-in');
  if (session.aal !== 'aal2') redirect('/admin/mfa');
  return session;
});

/** Calls the API as the staff member. MFA and expiry problems become redirects. */
export async function staffApi<T>(
  path: string,
  init: { method?: 'GET' | 'POST' | 'PUT' | 'DELETE'; body?: unknown } = {},
): Promise<ApiResult<T>> {
  const session = await requireStaffSession();
  const result = await apiRequest<T>(path, { ...init, token: session.accessToken });
  if (!result.ok) {
    if (result.problem.code === 'mfa_required') {
      // Only an aal1 session belongs on the MFA page. If the API still says mfa_required for
      // our aal2 token, redirecting would loop (MFA page → /admin → here), so surface it.
      if (session.aal !== 'aal2') redirect('/admin/mfa');
      return {
        ok: false,
        problem: {
          ...result.problem,
          detail:
            'The API did not accept this two-factor session. Sign out and sign in again; if it persists, check the API and Supabase JWT settings.',
        },
      };
    }
    // The API rejected a token Supabase still accepts: send to sign-in in "expired" mode,
    // which offers sign-out instead of bouncing back here.
    if (result.problem.status === 401) redirect('/admin/sign-in?expired=1');
  }
  return result;
}

/**
 * The caller's staff roles, from GET /v1/me (only `staff_roles` is kept; the rest of the
 * profile is discarded server-side and never rendered). Used to shape navigation; the API
 * enforces roles on every admin endpoint regardless.
 */
export const loadStaffRoles = cache(
  async (): Promise<{ ok: true; roles: StaffRole[] } | { ok: false; problem: Problem }> => {
    const result = await staffApi<{ staff_roles?: unknown }>('/v1/me');
    if (!result.ok) return result;
    const roles = Array.isArray(result.data.staff_roles) ? result.data.staff_roles : [];
    return {
      ok: true,
      roles: roles.filter((r): r is StaffRole => (STAFF_ROLES as readonly unknown[]).includes(r)),
    };
  },
);

/** Roles, or null when they couldn't be loaded. */
export async function getStaffRoles(): Promise<StaffRole[] | null> {
  const result = await loadStaffRoles();
  return result.ok ? result.roles : null;
}

export function isUuid(value: unknown): value is string {
  return (
    typeof value === 'string' &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)
  );
}
