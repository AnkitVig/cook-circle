/**
 * Gathering display rules (spec 020 US3). The server decides who sees the address; these helpers
 * only choose words and next steps for what it returned. Pure, unit tested.
 */

export const KIND_EMOJI = { potluck: '🥘', lunch: '🥗', dinner: '🍽️' } as const;

export type GuestStatus = 'none' | 'pending' | 'accepted' | 'waitlisted';
export type Rsvp = 'invited' | 'going' | 'maybe' | 'declined';

/** The i18n key describing where the viewer stands. */
export function statusKey(isHost: boolean, status: GuestStatus | null, rsvp: Rsvp | null): string {
  if (isHost) return 'gatherings.youHost';
  if (status === 'accepted') return 'gatherings.youreGoing';
  if (status === 'pending') return 'gatherings.waitingForHost';
  if (status === 'waitlisted') return 'gatherings.onWaitlist';
  if (rsvp === 'maybe') return 'gatherings.youSaidMaybe';
  if (rsvp === 'declined') return 'gatherings.youCantGo';
  return 'gatherings.youreInvited';
}

/** Places left, or null when the guest limit isn't reached yet. */
export function placesLeft(limit: number, accepted: number): number {
  return Math.max(0, limit - accepted);
}

export function canClaim(
  slot: { claimed_by: unknown | null; claimed_by_me: boolean },
  iAmIn: boolean,
  iHaveOne: boolean,
): boolean {
  return iAmIn && slot.claimed_by === null && !iHaveOne;
}

/** Local start time built from a day offset and minutes after midnight (15-minute steps). */
export function startFrom(dayOffset: number, minutes: number, now: Date = new Date()): Date {
  const d = new Date(now);
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() + dayOffset);
  d.setMinutes(minutes);
  return d;
}

/** Default: tomorrow at 6:00 pm. */
export const DEFAULT_START = { dayOffset: 1, minutes: 18 * 60 };

export function isFuture(date: Date, now: Date = new Date()): boolean {
  return date.getTime() > now.getTime();
}

const STREET = /\d+\s*[A-Za-z]{2,}/;

/** Mirrors the server: a neighbourhood must not look like a street address. */
export function neighbourhoodOk(value: string): boolean {
  const v = value.trim();
  return v.length >= 1 && v.length <= 60 && !STREET.test(v);
}

export function timeLabel(minutes: number, locale?: string): string {
  const d = new Date(2000, 0, 1, Math.floor(minutes / 60), minutes % 60);
  return d.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' });
}
