import type { Targets } from './types';

/** Approximate energy per gram, used only to explain how macros relate to calories (FR-04). */
export const KCAL_PER_G = { protein: 4, carbs: 4, fat: 9 } as const;

export type MacroSplit = 'balanced' | 'higher_protein' | 'lower_carb';

/** Percent of calories from protein / carbs / fat. */
export const SPLITS: Record<MacroSplit, { protein: number; carbs: number; fat: number }> = {
  balanced: { protein: 25, carbs: 45, fat: 30 },
  higher_protein: { protein: 35, carbs: 35, fat: 30 },
  lower_carb: { protein: 30, carbs: 25, fat: 45 },
};

export const KCAL_RANGE = { min: 1000, max: 5000, step: 50 } as const;

export function gramsForSplit(kcal: number, split: MacroSplit) {
  const s = SPLITS[split];
  return {
    proteinG: Math.round((kcal * s.protein) / 100 / KCAL_PER_G.protein),
    carbsG: Math.round((kcal * s.carbs) / 100 / KCAL_PER_G.carbs),
    fatG: Math.round((kcal * s.fat) / 100 / KCAL_PER_G.fat),
  };
}

/** Energy implied by gram targets; shown next to the calorie goal, never written over it. */
export function kcalFromMacros(proteinG: number, carbsG: number, fatG: number): number {
  return proteinG * KCAL_PER_G.protein + carbsG * KCAL_PER_G.carbs + fatG * KCAL_PER_G.fat;
}

export type TargetError = 'negative' | 'not_whole' | 'kcal_out_of_range';

export function validateTargets(
  t: Pick<Targets, 'mode' | 'kcal' | 'proteinG' | 'carbsG' | 'fatG'>,
): TargetError[] {
  if (t.mode !== 'custom') return [];
  const errors = new Set<TargetError>();
  for (const v of [t.kcal, t.proteinG, t.carbsG, t.fatG]) {
    if (v === null) continue;
    if (v < 0) errors.add('negative');
    if (!Number.isInteger(v)) errors.add('not_whole');
  }
  if (t.kcal !== null && t.kcal >= 0 && (t.kcal < KCAL_RANGE.min || t.kcal > KCAL_RANGE.max)) {
    errors.add('kcal_out_of_range');
  }
  return [...errors];
}
