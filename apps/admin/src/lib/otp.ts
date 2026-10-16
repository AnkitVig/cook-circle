import 'server-only';

import { apiRequest } from '@/lib/api';
import type { OtpState } from '@/lib/form-state';
import type { Realm } from '@/lib/supabase/config';
import { createSupabase } from '@/lib/supabase/server';
import { allowAuthAttempt } from '@/lib/throttle';

const EMAIL_RE = /^[^\s@]{1,64}@[^\s@]{1,255}\.[^\s@]{2,}$/;
const CODE_RE = /^\d{6,10}$/;

const NOT_CONFIGURED = 'Sign-in is not configured on this server.';
const SENT = 'If that email has a CookCircle account, we sent it a sign-in code.';
const SLOW_DOWN = 'Too many attempts. Wait a few minutes and try again.';
const BAD_CODE = "That code didn't work or has expired. Check it, or send a new one.";

/**
 * Email one-time code flow shared by the staff console and the public deletion page.
 * - Never creates accounts (`shouldCreateUser: false`).
 * - Sending always shows the same notice, whatever Supabase answers (unknown email, resend
 *   limit, ...), so the form can't reveal who has an account. Our own throttle (lib/throttle)
 *   runs first and treats every email the same.
 * - Staff realm: after the code verifies, the account must hold a staff role (GET /v1/me
 *   works at aal1); otherwise the session is dropped, so non-staff users never reach TOTP
 *   enrolment.
 * Returns a new form state, or null when the code verified and the caller should redirect.
 */
export async function handleOtp(realm: Realm, formData: FormData): Promise<OtpState | null> {
  const intent = formData.get('intent');
  const email = String(formData.get('email') ?? '')
    .trim()
    .toLowerCase();

  if (intent === 'restart') return { step: 'email' };
  if (!EMAIL_RE.test(email) || email.length > 320) {
    return { step: 'email', error: 'Enter a valid email address.' };
  }

  const supabase = await createSupabase(realm);
  if (!supabase) return { step: 'email', email, error: NOT_CONFIGURED };

  if (intent === 'send') {
    if (!(await allowAuthAttempt('send', email))) {
      return { step: 'email', email, error: SLOW_DOWN };
    }
    // The result is deliberately ignored: every outcome shows the same notice.
    await supabase.auth.signInWithOtp({ email, options: { shouldCreateUser: false } });
    return { step: 'code', email, notice: SENT };
  }

  if (intent === 'verify') {
    const token = String(formData.get('code') ?? '').replace(/\s/g, '');
    if (!CODE_RE.test(token)) {
      return { step: 'code', email, error: 'Enter the code from the email (digits only).' };
    }
    if (!(await allowAuthAttempt('verify', email))) {
      return { step: 'code', email, error: SLOW_DOWN };
    }
    const { data, error } = await supabase.auth.verifyOtp({ email, token, type: 'email' });
    if (error || !data.session) {
      return { step: 'code', email, error: error?.status === 429 ? SLOW_DOWN : BAD_CODE };
    }

    if (realm === 'staff') {
      const me = await apiRequest<{ staff_roles?: unknown }>('/v1/me', {
        token: data.session.access_token,
      });
      const isStaff = me.ok && Array.isArray(me.data.staff_roles) && me.data.staff_roles.length > 0;
      if (!isStaff) {
        await supabase.auth.signOut({ scope: 'local' });
        return {
          step: 'email',
          error: me.ok
            ? 'This account does not have staff access.'
            : `We couldn't confirm staff access: ${me.problem.title}`,
        };
      }
    }
    return null;
  }

  return { step: 'email', error: 'Something went wrong. Try again.' };
}
