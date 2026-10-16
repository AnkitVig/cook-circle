import type { Preferences as ApiPreferences, TargetsIn, TargetsOut } from 'api-client';

import type { Allergen, Preferences, SpiceLevel, Targets } from '@/domain/types';

/**
 * Maps between the device (guest) shapes in `domain/types` and the API's shapes, so the same
 * onboarding/settings screens work in both modes. Pure, unit tested.
 */

const DEVICE_ALLERGENS: Allergen[] = [
  'peanut',
  'tree_nut',
  'milk',
  'egg',
  'wheat',
  'soy',
  'fish',
  'shellfish',
  'sesame',
  'mustard',
];

export function prefsToApi(prefs: Preferences, existing?: ApiPreferences | null): ApiPreferences {
  // Keep server-only fields (dislikes, sulphites, sharing choice) the device UI doesn't edit.
  const serverOnlyAllergens = (existing?.allergens ?? []).filter(
    (a) => !DEVICE_ALLERGENS.includes(a as Allergen),
  );
  return {
    cuisines: [...prefs.cuisines],
    diet_pattern: prefs.diet,
    exclusions: [...prefs.exclusions],
    allergens: [...new Set([...prefs.allergens, ...serverOnlyAllergens])],
    spice_level: prefs.spice,
    disliked_ingredient_ids: existing?.disliked_ingredient_ids ?? [],
    share_exclusions_with_household: existing?.share_exclusions_with_household ?? true,
  };
}

export function prefsFromApi(api: ApiPreferences, householdSize: number): Preferences {
  const spice = Math.max(0, Math.min(2, api.spice_level ?? 1)) as SpiceLevel;
  return {
    cuisines: api.cuisines ?? [],
    householdSize: Math.max(1, householdSize),
    diet: api.diet_pattern ?? 'none',
    exclusions: api.exclusions ?? [],
    allergens: (api.allergens ?? []).filter((a): a is Allergen =>
      DEVICE_ALLERGENS.includes(a as Allergen),
    ),
    spice,
  };
}

export function targetsToApi(t: Omit<Targets, 'effectiveFrom'>): TargetsIn {
  if (t.mode !== 'custom') return { mode: t.mode };
  return { mode: 'custom', kcal: t.kcal, protein_g: t.proteinG, carb_g: t.carbsG, fat_g: t.fatG };
}

const num = (v: string | null | undefined): number | null => {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export function targetsFromApi(t: TargetsOut | null | undefined): Targets {
  if (!t) {
    return {
      mode: 'none',
      kcal: null,
      proteinG: null,
      carbsG: null,
      fatG: null,
      effectiveFrom: new Date().toISOString().slice(0, 10),
    };
  }
  return {
    mode: t.mode,
    kcal: num(t.kcal),
    proteinG: num(t.protein_g),
    carbsG: num(t.carb_g),
    fatG: num(t.fat_g),
    effectiveFrom: t.effective_from.slice(0, 10),
  };
}
