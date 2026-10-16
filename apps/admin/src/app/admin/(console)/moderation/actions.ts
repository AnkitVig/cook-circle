'use server';

import { revalidatePath } from 'next/cache';

import { seg } from '@/lib/api';
import type { ActionResult } from '@/lib/form-state';
import { ACTION_VALUES, actionLabel, type ModerationAction } from '@/lib/moderation';
import { idempotencyKey, isUuid, problemMessage, requireRole, staffApi } from '@/lib/staff';
import type { ModerationActionIn, ModerationCase } from '@/lib/types';

/**
 * POST /v1/admin/moderation/cases/{id}/actions with the form's Idempotency-Key, so a double
 * submit or retry replays the first decision instead of acting twice. Session, MFA and the
 * trust_safety role are re-checked here and enforced again by the API.
 */
export async function moderationActionAction(
  _prev: ActionResult,
  fd: FormData,
): Promise<ActionResult> {
  const denied = await requireRole('trust_safety');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return { error: 'This form expired. Reload the page and try again.' };
  const caseId = fd.get('case_id');
  if (!isUuid(caseId)) return { error: 'Unknown case.' };
  const action = String(fd.get('action') ?? '') as ModerationAction;
  if (!ACTION_VALUES.includes(action)) return { error: 'Choose an action.' };
  const note = String(fd.get('note') ?? '').trim();
  if (note.length < 3 || note.length > 1000) {
    return { error: 'Write a note between 3 and 1000 characters explaining the decision.' };
  }
  // suspend_days is sent only with a suspension, so the audit record never shows a default.
  const body: ModerationActionIn = { action, note, suspend_days: null };
  if (action === 'suspend_posting') {
    const days = Number(fd.get('suspend_days'));
    if (!Number.isInteger(days) || days < 1 || days > 365) {
      return { error: 'Suspension length: a whole number of days from 1 to 365.' };
    }
    body.suspend_days = days;
  }

  const result = await staffApi<ModerationCase>(
    `/v1/admin/moderation/cases/${seg(caseId)}/actions`,
    { method: 'POST', body, idempotencyKey: key },
  );
  if (!result.ok) return { error: problemMessage(result.problem) };
  revalidatePath('/admin/moderation');
  revalidatePath(`/admin/moderation/${caseId}`);
  return {
    ok: true,
    message: `${actionLabel(action)} recorded. The case is now ${result.data.status}.`,
  };
}
