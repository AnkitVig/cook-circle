'use server';

import { redirect } from 'next/navigation';

import { apiRequest } from '@/lib/api';
import type { MfaState } from '@/lib/form-state';
import { isUuid } from '@/lib/staff';
import { createSupabase, verifiedSession } from '@/lib/supabase/server';
import { allowAuthAttempt } from '@/lib/throttle';

async function signedInClient() {
  const supabase = await createSupabase('staff');
  if (!supabase) redirect('/admin/sign-in');
  const session = await verifiedSession(supabase);
  if (!session) redirect('/admin/sign-in');
  return { supabase, session };
}

/**
 * Starts TOTP enrolment. Only accounts that already hold a staff role may enrol (checked
 * again here, not just at sign-in). Stale unverified factors are removed first.
 */
export async function startEnrollmentAction(): Promise<MfaState> {
  const { supabase, session } = await signedInClient();
  const me = await apiRequest<{ staff_roles?: unknown }>('/v1/me', {
    token: session.accessToken,
  });
  if (!me.ok)
    return { step: 'start', error: `We couldn't confirm staff access: ${me.problem.title}` };
  if (!Array.isArray(me.data.staff_roles) || me.data.staff_roles.length === 0) {
    return { step: 'start', error: 'This account does not have staff access.' };
  }
  const { data: factors } = await supabase.auth.mfa.listFactors();
  if (factors?.totp.length) {
    return {
      step: 'start',
      error: 'An authenticator is already set up. Reload and enter its code.',
    };
  }
  for (const f of factors?.all ?? []) {
    if (f.factor_type === 'totp' && f.status === 'unverified') {
      await supabase.auth.mfa.unenroll({ factorId: f.id });
    }
  }
  const { data, error } = await supabase.auth.mfa.enroll({
    factorType: 'totp',
    issuer: 'CookCircle',
    friendlyName: `CookCircle staff ${new Date().toISOString().slice(0, 10)}`,
  });
  if (error || !data) {
    return { step: 'start', error: 'Could not start authenticator setup. Try again.' };
  }
  const qr = data.totp.qr_code;
  return {
    step: 'verify',
    factorId: data.id,
    // Only accept an SVG data URI (rendered via <img>, which never executes scripts).
    qrCode: qr.startsWith('data:image/svg+xml') ? qr : undefined,
    secret: data.totp.secret,
  };
}

/** Verifies a TOTP code; on success the session is upgraded to aal2 and cookies rewritten. */
export async function verifyTotpAction(prev: MfaState, formData: FormData): Promise<MfaState> {
  const { supabase, session } = await signedInClient();
  const factorId = formData.get('factorId');
  const code = String(formData.get('code') ?? '').replace(/\s/g, '');
  if (!isUuid(factorId)) return { ...prev, error: 'Something went wrong. Reload the page.' };
  if (!/^\d{6}$/.test(code)) return { ...prev, error: 'Enter the 6-digit code from your app.' };
  if (!(await allowAuthAttempt('totp', session.userId))) {
    return { ...prev, error: 'Too many attempts. Wait a few minutes and try again.' };
  }

  const { error } = await supabase.auth.mfa.challengeAndVerify({ factorId, code });
  if (error) {
    return {
      ...prev,
      error:
        error.status === 429
          ? 'Too many attempts. Wait a minute and try again.'
          : "That code didn't match. Check your device's clock and try the newest code.",
    };
  }
  redirect('/admin');
}
