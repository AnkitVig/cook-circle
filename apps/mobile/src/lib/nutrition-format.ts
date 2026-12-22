/**
 * Nutrition display rules (constitution III, Part 1d). Pure, unit tested.
 *
 * - Unknown (null / missing / unparsable) is shown as "—", never 0.
 * - A real, known zero is a value and is shown as "0".
 * - Rounding mirrors the API's shared display rule (services/api nutrition/rounding.py):
 *   energy to the nearest 5 kcal, sodium to 5 mg, other macros to 1 g (0.1 g below 1 g).
 * - Rounding is for display only; never do arithmetic on the output.
 */
export const DASH = '—';

export type NutrientCode =
  | 'energy_kcal'
  | 'protein_g'
  | 'carb_g'
  | 'fat_g'
  | 'fibre_g'
  | 'sugars_g'
  | 'sat_fat_g'
  | 'sodium_mg';

export const CORE_NUTRIENTS: NutrientCode[] = ['energy_kcal', 'protein_g', 'carb_g', 'fat_g'];

export const NUTRIENT_UNIT: Record<NutrientCode, string> = {
  energy_kcal: 'kcal',
  protein_g: 'g',
  carb_g: 'g',
  fat_g: 'g',
  fibre_g: 'g',
  sugars_g: 'g',
  sat_fat_g: 'g',
  sodium_mg: 'mg',
};

/** Parses a decimal string/number; anything unknown becomes null (never 0). */
export function parseNutrient(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const n = typeof value === 'number' ? value : Number(String(value).replace(',', '.'));
  return Number.isFinite(n) ? n : null;
}

function trim(n: number): string {
  const s = String(Math.round(n * 10) / 10);
  return s === '-0' ? '0' : s;
}

/** Rounded display string for a known value, or "—" for unknown. */
export function displayNutrient(code: string, value: unknown): string {
  const n = parseNutrient(value);
  if (n === null) return DASH;
  if (code === 'energy_kcal' || code === 'sodium_mg') return trim(Math.round(n / 5) * 5);
  if (Math.abs(n) < 1) return trim(Math.round(n * 10) / 10);
  return trim(Math.round(n));
}

/** "450 kcal" / "22 g", or "—" (no unit) when unknown. */
export function displayWithUnit(code: string, value: unknown): string {
  const shown = displayNutrient(code, value);
  if (shown === DASH) return DASH;
  const unit = NUTRIENT_UNIT[code as NutrientCode] ?? '';
  return unit ? `${shown} ${unit}` : shown;
}

/**
 * Value of one nutrient from a snapshot shaped like the API's (`{ nutrients: { code: { value,
 * display? } | null } }`). Prefers the server's own `display` string. Unknown → "—".
 */
export function snapshotNutrient(snapshot: unknown, code: string): string {
  if (!snapshot || typeof snapshot !== 'object') return DASH;
  const nutrients = (snapshot as { nutrients?: Record<string, unknown> }).nutrients;
  const entry = nutrients?.[code];
  if (!entry || typeof entry !== 'object') return DASH;
  const { display, value } = entry as { display?: unknown; value?: unknown };
  if (typeof display === 'string' && display !== '' && parseNutrient(value) !== null)
    return display;
  return displayNutrient(code, value);
}

/**
 * Card brief: only the parts that are known, e.g. ["450 kcal", "22 g protein"].
 * An empty list means nothing is known and the card shows no nutrition line at all.
 */
export function briefParts(
  brief: { kcal: string | null; protein_g: string | null } | null | undefined,
  proteinLabel: string,
): string[] {
  if (!brief) return [];
  const parts: string[] = [];
  const kcal = displayNutrient('energy_kcal', brief.kcal);
  if (kcal !== DASH) parts.push(`${kcal} kcal`);
  const protein = displayNutrient('protein_g', brief.protein_g);
  if (protein !== DASH) parts.push(`${protein} g ${proteinLabel}`);
  return parts;
}

/**
 * Neutral progress toward a target (0..1, capped). Returns null when either side is unknown
 * or there is no positive target, so no bar is drawn rather than a misleading one.
 */
export function progressFraction(total: unknown, target: unknown): number | null {
  const t = parseNutrient(total);
  const goal = parseNutrient(target);
  if (t === null || goal === null || goal <= 0) return null;
  return Math.max(0, Math.min(1, t / goal));
}
