'use server';

import { revalidatePath } from 'next/cache';

import { seg } from '@/lib/api';
import type { ActionResult } from '@/lib/form-state';
import { getStaffRoles, isUuid, STAFF_ROLES, staffApi, type StaffRole } from '@/lib/staff';

function parse(formData: FormData): { userId: string; role: StaffRole } | { error: string } {
  const userId = String(formData.get('user_id') ?? '').trim();
  const role = String(formData.get('role') ?? '');
  if (!isUuid(userId)) return { error: 'Enter the user ID as a UUID.' };
  if (!(STAFF_ROLES as readonly string[]).includes(role)) return { error: 'Choose a role.' };
  return { userId: userId.toLowerCase(), role: role as StaffRole };
}

async function requireAdmin(): Promise<ActionResult | null> {
  const roles = await getStaffRoles();
  return roles?.includes('admin') ? null : { error: 'Only admins can change staff roles.' };
}

export async function grantRoleAction(
  _prev: ActionResult,
  formData: FormData,
): Promise<ActionResult> {
  const denied = await requireAdmin();
  if (denied) return denied;
  const input = parse(formData);
  if ('error' in input) return input;
  const result = await staffApi('/v1/admin/staff-roles', {
    method: 'POST',
    body: { user_id: input.userId, role: input.role },
  });
  if (!result.ok) return { error: result.problem.title };
  revalidatePath('/admin/staff');
  return { ok: true, message: `Granted ${input.role} to ${input.userId}.` };
}

export async function revokeRoleAction(
  _prev: ActionResult,
  formData: FormData,
): Promise<ActionResult> {
  const denied = await requireAdmin();
  if (denied) return denied;
  const input = parse(formData);
  if ('error' in input) return input;
  const result = await staffApi(`/v1/admin/staff-roles/${seg(input.userId)}/${seg(input.role)}`, {
    method: 'DELETE',
  });
  if (!result.ok) return { error: result.problem.title };
  revalidatePath('/admin/staff');
  return { ok: true, message: `Revoked ${input.role} from ${input.userId}.` };
}
