import type { Deduction, PantryItem, Recipe, RecipeIngredient, Unit } from './types';

/**
 * Quantities are kept to 3 decimals so repeated scaling never drifts.
 * The domain API will use Decimal; this device-only prototype rounds explicitly instead.
 */
export function round3(value: number): number {
  return Math.round(value * 1000) / 1000;
}

/** Deterministic yield scaling: doubling servings doubles every amount (FR-07). */
export function scaleAmount(amount: number, fromServings: number, toServings: number): number {
  if (fromServings <= 0 || toServings < 0) throw new Error('Servings must be positive');
  return round3((amount * toServings) / fromServings);
}

export function scaleIngredients(recipe: Recipe, servings: number): RecipeIngredient[] {
  return recipe.ingredients.map((ri) => ({
    ...ri,
    amount: scaleAmount(ri.amount, recipe.servings, servings),
  }));
}

export type CoverageStatus = 'have' | 'short' | 'check_amount' | 'missing';

export type IngredientCoverage = {
  ingredientId: string;
  needed: number;
  unit: Unit;
  status: CoverageStatus;
  pantryItem: PantryItem | null;
};

/** Pantry presence never implies enough stock: unknown amounts or different units mean "check amount". */
export function coverageFor(needed: RecipeIngredient, pantry: PantryItem[]): IngredientCoverage {
  const item = pantry.find((p) => p.ingredientId === needed.ingredientId) ?? null;
  const base = {
    ingredientId: needed.ingredientId,
    needed: needed.amount,
    unit: needed.unit,
    pantryItem: item,
  };
  if (!item) return { ...base, status: 'missing' };
  if (item.quantity === null || item.unit !== needed.unit)
    return { ...base, status: 'check_amount' };
  return { ...base, status: item.quantity >= needed.amount ? 'have' : 'short' };
}

export function recipeCoverage(recipe: Recipe, servings: number, pantry: PantryItem[]) {
  return scaleIngredients(recipe, servings).map((ri) => coverageFor(ri, pantry));
}

/**
 * Build the reviewable deduction list for "I cooked this" (FR-08).
 * `used` holds the amounts the cook confirmed; 0 means the ingredient was not used.
 * Nothing changes until `applyDeductions` runs on the confirmed plan.
 */
export function planDeductions(
  recipe: Recipe,
  servings: number,
  pantry: PantryItem[],
  used: Record<string, number> = {},
): Deduction[] {
  return scaleIngredients(recipe, servings).map((ri) => {
    const amount = round3(used[ri.ingredientId] ?? ri.amount);
    const item = pantry.find((p) => p.ingredientId === ri.ingredientId) ?? null;
    const base = {
      ingredientId: ri.ingredientId,
      pantryItemId: item?.id ?? null,
      used: amount,
      unit: ri.unit,
      before: item?.quantity ?? null,
    };
    if (amount <= 0) return { ...base, after: base.before, status: 'skipped' };
    if (!item) return { ...base, after: null, status: 'not_in_pantry' };
    // Unknown stock stays unknown; a unit mismatch has no verified conversion, so never guess.
    if (item.quantity === null || item.unit !== ri.unit) {
      return { ...base, after: item.quantity, status: 'verify_remaining' };
    }
    if (item.quantity >= amount)
      return { ...base, after: round3(item.quantity - amount), status: 'deducted' };
    return { ...base, after: 0, status: 'insufficient' };
  });
}

export function applyDeductions(pantry: PantryItem[], deductions: Deduction[]): PantryItem[] {
  const changes = new Map(
    deductions
      .filter((d) => (d.status === 'deducted' || d.status === 'insufficient') && d.pantryItemId)
      .map((d) => [d.pantryItemId as string, d.after]),
  );
  return pantry.map((p) => (changes.has(p.id) ? { ...p, quantity: changes.get(p.id) ?? null } : p));
}

/** Undo adds a compensating change instead of erasing history (FR-08). */
export function reverseDeductions(
  pantry: PantryItem[],
  deductions: Deduction[],
  now: string,
  newId: () => string,
): PantryItem[] {
  let next = [...pantry];
  for (const d of deductions) {
    if (d.status !== 'deducted' && d.status !== 'insufficient') continue;
    const restored = round3((d.before ?? 0) - (d.after ?? 0));
    const index = next.findIndex((p) => p.id === d.pantryItemId);
    if (index >= 0) {
      const item = next[index];
      next[index] = {
        ...item,
        quantity: item.quantity === null ? null : round3(item.quantity + restored),
      };
    } else {
      next = [
        ...next,
        {
          id: newId(),
          ingredientId: d.ingredientId,
          quantity: restored,
          unit: d.unit,
          addedAt: now,
        },
      ];
    }
  }
  return next;
}
