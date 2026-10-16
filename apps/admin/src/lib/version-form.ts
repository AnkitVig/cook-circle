import 'server-only';

import { isUuid } from '@/lib/staff';
import { CUISINES, MEAL_TYPES, UNITS, type VersionIn } from '@/lib/types';

/** Shape the editor posts for each ingredient line (JSON in the `ingredients` field). */
export type LineDraft = {
  ingredient_id: string;
  amount: string;
  unit: string;
  food_state: string;
  optional: boolean;
  preparation_note: string;
};

const AMOUNT_RE = /^\d{1,7}(\.\d{1,3})?$/;
const STATE_RE = /^[a-z_]{2,30}$/;

function str(fd: FormData, key: string): string {
  const v = fd.get(key);
  return typeof v === 'string' ? v.trim() : '';
}

function lines(text: string, max: number, maxLen: number): string[] | null {
  const out = text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);
  return out.length <= max && out.every((l) => l.length <= maxLen) ? out : null;
}

function list(text: string): string[] | null {
  const out = text
    .split(',')
    .map((l) => l.trim().toLowerCase())
    .filter(Boolean);
  return out.length <= 20 && out.every((l) => /^[a-z0-9_ -]{1,40}$/.test(l)) ? out : null;
}

function int(text: string, min: number, max: number): number | null {
  if (!/^\d{1,4}$/.test(text)) return null;
  const n = Number(text);
  return n >= min && n <= max ? n : null;
}

/**
 * Validates the version editor's form into the API's VersionIn. The API validates again
 * (and owns the rules); this gives editors fast, specific messages and keeps junk out.
 */
export function parseVersion(
  fd: FormData,
): { ok: true; value: VersionIn } | { ok: false; error: string } {
  const title = str(fd, 'title');
  if (title.length < 1 || title.length > 120)
    return { ok: false, error: 'Title must be 1–120 characters.' };
  const summary = str(fd, 'summary');
  if (summary.length > 500) return { ok: false, error: 'Summary must be at most 500 characters.' };
  const emoji = str(fd, 'emoji');
  if (emoji.length > 16) return { ok: false, error: 'Emoji is too long.' };
  const cuisine = str(fd, 'cuisine');
  if (!(CUISINES as readonly string[]).includes(cuisine))
    return { ok: false, error: 'Choose a cuisine.' };
  const mealTypes = fd.getAll('meal_types').map(String);
  if (!mealTypes.every((m) => (MEAL_TYPES as readonly string[]).includes(m))) {
    return { ok: false, error: 'Unknown meal type.' };
  }
  const categories = list(str(fd, 'categories'));
  const equipment = list(str(fd, 'equipment'));
  if (!categories || !equipment) {
    return { ok: false, error: 'Categories and equipment: up to 20 comma-separated words each.' };
  }
  const steps = lines(str(fd, 'steps'), 60, 2000);
  if (!steps || steps.length === 0)
    return { ok: false, error: 'Add at least one step (one per line).' };
  const yieldServings = int(str(fd, 'yield_servings'), 1, 100);
  if (!yieldServings) return { ok: false, error: 'Yield must be 1–100 servings.' };
  const time = int(str(fd, 'time_minutes'), 1, 1440);
  if (!time) return { ok: false, error: 'Time must be 1–1440 minutes.' };
  const spice = int(str(fd, 'spice'), 0, 2);
  if (spice === null) return { ok: false, error: 'Spice must be 0, 1 or 2.' };
  const rightsId = str(fd, 'rights_id');
  if (rightsId && !isUuid(rightsId))
    return { ok: false, error: 'Content rights ID must be a UUID.' };
  const assumptions = lines(str(fd, 'nutrition_assumptions'), 30, 300);
  if (!assumptions) return { ok: false, error: 'Too many or too long nutrition assumptions.' };

  let raw: unknown;
  try {
    raw = JSON.parse(str(fd, 'ingredients') || '[]');
  } catch {
    return { ok: false, error: 'Ingredient lines could not be read. Reload and try again.' };
  }
  if (!Array.isArray(raw) || raw.length === 0 || raw.length > 100) {
    return { ok: false, error: 'Add between 1 and 100 ingredient lines.' };
  }
  const ingredients: VersionIn['ingredients'] = [];
  for (const [i, item] of raw.entries()) {
    const line = item as Partial<LineDraft>;
    const n = i + 1;
    if (!isUuid(line.ingredient_id))
      return { ok: false, error: `Line ${n}: choose an ingredient.` };
    const amount = String(line.amount ?? '').trim();
    if (amount && (!AMOUNT_RE.test(amount) || Number(amount) <= 0)) {
      return {
        ok: false,
        error: `Line ${n}: amount must be a positive number (up to 3 decimals), or empty for unknown.`,
      };
    }
    if (!(UNITS as readonly string[]).includes(String(line.unit))) {
      return { ok: false, error: `Line ${n}: choose a unit.` };
    }
    const state = String(line.food_state || 'raw');
    if (!STATE_RE.test(state))
      return { ok: false, error: `Line ${n}: food state must be lowercase words.` };
    const note = String(line.preparation_note ?? '').trim();
    if (note.length > 200) return { ok: false, error: `Line ${n}: note is too long.` };
    ingredients.push({
      ingredient_id: line.ingredient_id,
      amount: amount || null,
      unit: line.unit as (typeof UNITS)[number],
      food_state: state,
      optional: Boolean(line.optional),
      preparation_note: note || null,
    });
  }

  return {
    ok: true,
    value: {
      title,
      summary: summary || null,
      emoji: emoji || null,
      cuisine: cuisine as (typeof CUISINES)[number],
      meal_types: mealTypes as (typeof MEAL_TYPES)[number][],
      categories,
      equipment,
      steps,
      yield_servings: yieldServings,
      time_minutes: time,
      spice,
      rights_id: rightsId || null,
      nutrition_assumptions: assumptions,
      ingredients,
    },
  };
}
