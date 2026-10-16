'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import { apiRequest } from '@/lib/api';
import type { ActionResult, OtpState } from '@/lib/form-state';
import { handleOtp } from '@/lib/otp';
import { createSupabase, verifiedSession } from '@/lib/supabase/server';

const PAGE = '/account/delete';
const RECENT_AUTH_SECONDS = 15 * 60;

export async function accountOtpAction(_prev: OtpState, formData: FormData): Promise<OtpState> {
  const next = await handleOtp('account', formData);
  if (next === null) redirect(PAGE);
  return next;
}

/** Re-verifies the account session inside every action (never trusts the page check). */
async function accountToken(): Promise<string | null> {
  const supabase = await createSupabase('account');
  if (!supabase) return null;
  const session = await verifiedSession(supabase);
  return session?.accessToken ?? null;
}

export async function requestDeletionAction(
  _prev: ActionResult,
  formData: FormData,
): Promise<ActionResult> {
  if (formData.get('confirm') !== 'yes') {
    return { error: 'Tick the box to confirm you understand what deletion does.' };
  }
  const supabase = await createSupabase('account');
  const session = supabase ? await verifiedSession(supabase) : null;
  if (!supabase || !session) redirect(PAGE);
  // Sensitive action: require a sign-in from the last few minutes (requirements §14
  // "reauthentication for sensitive actions"), not just any live session.
  const nowSeconds = Math.floor(Date.now() / 1000);
  if (!session.authTime || nowSeconds - session.authTime > RECENT_AUTH_SECONDS) {
    await supabase.auth.signOut({ scope: 'local' });
    redirect(`${PAGE}?reauth=1`);
  }
  const result = await apiRequest<{ due_at: string }>('/v1/me/deletion', {
    method: 'POST',
    token: session.accessToken,
  });
  if (!result.ok) return { error: result.problem.title };
  revalidatePath(PAGE);
  return { ok: true, message: 'Your account deletion is scheduled.' };
}

export async function cancelDeletionAction(): Promise<ActionResult> {
  const token = await accountToken();
  if (!token) redirect(PAGE);
  const result = await apiRequest<void>('/v1/me/deletion', { method: 'DELETE', token });
  if (!result.ok) return { error: result.problem.title };
  revalidatePath(PAGE);
  return { ok: true, message: 'Deletion cancelled. Your account stays active.' };
}

export async function accountSignOutAction(): Promise<void> {
  const supabase = await createSupabase('account');
  if (supabase) await supabase.auth.signOut({ scope: 'local' });
  redirect(PAGE);
}
