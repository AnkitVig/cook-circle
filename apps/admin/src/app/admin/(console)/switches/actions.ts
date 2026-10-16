'use server';

import { revalidatePath } from 'next/cache';

import { seg } from '@/lib/api';
import type { ActionResult } from '@/lib/form-state';
import { getStaffRoles, staffApi } from '@/lib/staff';

const KEY_RE = /^[a-z0-9_]+(\.[a-z0-9_]+)+$/;

/** PUT /v1/admin/switches/{key}. Session, MFA and the admin role are re-checked here and by the API. */
export async function setSwitchAction(
  _prev: ActionResult,
  formData: FormData,
): Promise<ActionResult> {
  const key = String(formData.get('key') ?? '');
  const enabled = formData.get('enabled');
  const reason = String(formData.get('reason') ?? '').trim();

  const roles = await getStaffRoles();
  if (!roles?.includes('admin')) return { error: 'Only admins can change kill switches.' };
  if (!KEY_RE.test(key) || key.length > 100) return { error: 'Unknown switch.' };
  if (enabled !== 'true' && enabled !== 'false') return { error: 'Choose on or off.' };
  if (reason.length < 3 || reason.length > 300) {
    return { error: 'Give a reason between 3 and 300 characters.' };
  }

  const result = await staffApi(`/v1/admin/switches/${seg(key)}`, {
    method: 'PUT',
    body: { enabled: enabled === 'true', reason },
  });
  if (!result.ok) return { error: result.problem.title };
  revalidatePath('/admin/switches');
  return { ok: true, message: `${key} is now ${enabled === 'true' ? 'on' : 'off'}.` };
}
