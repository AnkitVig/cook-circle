import { DASH, displayNutrient, parseNutrient, snapshotNutrient } from '@/lib/nutrition-format';

/** Diary helpers (FR-09, E06-T05). Pure, unit tested. */

/** Local calendar date as YYYY-MM-DD (the diary day is a local date, §16). */
export function localDate(d: Date = new Date()): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export function shiftDate(date: string, days: number): string {
  const [y, m, d] = date.split('-').map(Number);
  return localDate(new Date(y, m - 1, d + days));
}

export type DayTotal = { code: string; total: string; known: number; incomplete: number };

/** Day total for one nutrient: "—" when nothing logged has it, never 0. */
export function dayTotal(
  nutrients: Record<
    string,
    { total: string | null; known_entries: number; incomplete_entries: number }
  >,
  code: string,
): DayTotal {
  const n = nutrients[code];
  return {
    code,
    total: n ? displayNutrient(code, n.total) : DASH,
    known: n?.known_entries ?? 0,
    incomplete: n?.incomplete_entries ?? 0,
  };
}

/** kcal for a diary entry's immutable snapshot, or "—". */
export function entryKcal(nutrition: unknown): string {
  return snapshotNutrient(nutrition, 'energy_kcal');
}

/** Manual-entry fields: empty input stays null (unknown), never 0. */
export function optionalNumber(text: string): number | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const n = parseNutrient(trimmed);
  return n !== null && n >= 0 ? n : null;
}

export function isInvalidOptional(text: string): boolean {
  return text.trim() !== '' && optionalNumber(text) === null;
}
