import { localDate, shiftDate } from './diary-format';

/**
 * Plan weeks run Monday–Sunday in the person's local calendar. Pure, unit tested.
 */
export function weekStartOf(date: string): string {
  const [y, m, d] = date.split('-').map(Number);
  const day = new Date(y, m - 1, d).getDay(); // 0 = Sunday
  const back = (day + 6) % 7; // days since Monday
  return shiftDate(date, -back);
}

export function weekDays(weekStart: string): string[] {
  return Array.from({ length: 7 }, (_, i) => shiftDate(weekStart, i));
}

export function thisWeek(now: Date = new Date()): string {
  return weekStartOf(localDate(now));
}

export const MEAL_SLOTS = ['breakfast', 'lunch', 'dinner', 'snack'] as const;
export type MealSlot = (typeof MEAL_SLOTS)[number];

/** Groups plan items by day and slot for the week grid. */
export function groupPlan<T extends { planned_on: string; meal_slot: string }>(
  items: T[],
  weekStart: string,
): { date: string; slots: { slot: MealSlot; items: T[] }[] }[] {
  return weekDays(weekStart).map((date) => ({
    date,
    slots: MEAL_SLOTS.map((slot) => ({
      slot,
      items: items.filter((i) => i.planned_on === date && i.meal_slot === slot),
    })),
  }));
}

/** Reservation summary for a planned meal: how many lines are fully held vs short. */
export function reservationSummary(
  lines: { outcome: 'reserved' | 'short' | 'not_in_pantry' | 'check_pantry' }[],
): { reserved: number; short: number; missing: number; check: number } {
  return {
    reserved: lines.filter((l) => l.outcome === 'reserved').length,
    short: lines.filter((l) => l.outcome === 'short').length,
    missing: lines.filter((l) => l.outcome === 'not_in_pantry').length,
    check: lines.filter((l) => l.outcome === 'check_pantry').length,
  };
}
