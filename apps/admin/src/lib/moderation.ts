/**
 * Trust & safety console vocabulary (E14-T04, FR-13). Mirrors the moderation API's enums in
 * services/api moderation/admin_routes.py; the API validates every value again.
 */
import type { ModerationActionIn } from '@/lib/types';

export const CASE_STATUSES = ['open', 'actioned', 'dismissed'] as const;
export const CASE_PRIORITIES = ['urgent', 'high', 'normal'] as const;
export const TARGET_TYPES = ['post', 'comment', 'profile', 'recipe', 'message'] as const;

export type ModerationAction = ModerationActionIn['action'];

/** Every action the API accepts, in the order staff see them, with what each one does. */
export const ACTIONS: { value: ModerationAction; label: string; effect: string }[] = [
  {
    value: 'dismiss',
    label: 'Dismiss',
    effect: 'No violation. Closes the case and its reports; nothing changes for the owner.',
  },
  {
    value: 'warn',
    label: 'Warn the owner',
    effect: 'The owner gets a moderation notice they can appeal. The content stays up.',
  },
  {
    value: 'hide',
    label: 'Hide',
    effect:
      'Hidden from everyone except the owner (a hold for recipes and profiles; a removed chat message). Can be restored.',
  },
  {
    value: 'remove',
    label: 'Remove',
    effect:
      'Deletes a post, tombstones a comment, withdraws a recipe or holds a profile. The case snapshot is kept as evidence.',
  },
  {
    value: 'suspend_posting',
    label: 'Suspend posting',
    effect:
      'The owner cannot create posts, comments or community recipes for the chosen number of days. Restoring this case lifts it.',
  },
  {
    value: 'restore',
    label: 'Restore',
    effect:
      'Undoes a hide: content becomes visible again and this case’s restrictions are lifted. Not possible for chat messages.',
  },
];

export const ACTION_VALUES = ACTIONS.map((a) => a.value);

const REASON_LABELS: Record<string, string> = {
  csam: 'Child safety',
  self_harm: 'Self-harm',
  eating_disorder: 'Disordered eating',
  diet_safety_watchlist: 'Diet-safety watch list',
  impersonation: 'Impersonation',
  copyright: 'Copyright',
  harassment: 'Harassment',
  hate: 'Hate',
  nudity: 'Nudity',
  violence: 'Violence',
  misinformation: 'False health claims',
  spam: 'Spam',
  other: 'Other',
};

export function reasonLabel(reason: string): string {
  return REASON_LABELS[reason] ?? reason.replaceAll('_', ' ');
}

export function actionLabel(action: string): string {
  return ACTIONS.find((a) => a.value === action)?.label ?? action.replaceAll('_', ' ');
}

export function when(iso: string | null | undefined): string {
  return iso ? `${new Date(iso).toISOString().slice(0, 16).replace('T', ' ')} UTC` : '—';
}

/** "due in 40 min", "3 h overdue" — relative to the time the page rendered. */
export function slaText(dueIso: string, now: number): string {
  const minutes = Math.round((new Date(dueIso).getTime() - now) / 60_000);
  const abs = Math.abs(minutes);
  const span =
    abs < 120
      ? `${abs} min`
      : abs < 48 * 60
        ? `${Math.round(abs / 60)} h`
        : `${Math.round(abs / 1440)} d`;
  return minutes >= 0 ? `due in ${span}` : `${span} overdue`;
}
