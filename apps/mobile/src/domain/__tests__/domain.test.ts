import { describe, expect, it } from '@jest/globals';

import { INGREDIENTS, searchIngredients } from '../catalog';
import { recipeCompatibility } from '../diet';
import {
  applyDeductions,
  coverageFor,
  planDeductions,
  reverseDeductions,
  scaleIngredients,
} from '../kitchen';
import { gramsForSplit, kcalFromMacros, validateTargets } from '../macros';
import { recommend } from '../recommend';
import { RECIPE_BY_ID, RECIPES } from '../recipes';
import type { PantryItem, Preferences, Recipe } from '../types';

const recipe = (id: string): Recipe => {
  const r = RECIPE_BY_ID.get(id);
  if (!r) throw new Error(id);
  return r;
};

const prefs = (over: Partial<Preferences> = {}): Preferences => ({
  cuisines: ['indian', 'american', 'canadian'],
  householdSize: 4,
  diet: 'none',
  exclusions: [],
  allergens: [],
  spice: 2,
  ...over,
});

let seq = 0;
const item = (
  ingredientId: string,
  quantity: number | null,
  unit: PantryItem['unit'],
): PantryItem => ({
  id: `p${++seq}`,
  ingredientId,
  quantity,
  unit,
  addedAt: '2026-10-10T00:00:00Z',
});

/** A pantry that fully covers a recipe at its own yield. */
const pantryFor = (r: Recipe): PantryItem[] =>
  r.ingredients.map((ri) => item(ri.ingredientId, ri.amount * 10, ri.unit));

describe('catalog', () => {
  it('has unique ids and every recipe ingredient exists', () => {
    const ids = INGREDIENTS.map((i) => i.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const r of RECIPES) for (const ri of r.ingredients) expect(ids).toContain(ri.ingredientId);
  });

  it('FR-03: aliases and names find the same canonical ingredient', () => {
    expect(searchIngredients('jeera')[0].id).toBe('cumin');
    expect(searchIngredients('cumin')[0].id).toBe('cumin');
    expect(searchIngredients('dahi')[0].id).toBe('yogurt');
    expect(searchIngredients('chana')[0].id).toBe('chickpeas');
    expect(searchIngredients('xyz')).toHaveLength(0);
  });
});

describe('diet safety (FR-05 hard exclusions)', () => {
  it('never marks a recipe with a declared allergen compatible', () => {
    for (const r of RECIPES) {
      const allergens = new Set(
        r.ingredients.flatMap(
          (ri) => INGREDIENTS.find((i) => i.id === ri.ingredientId)?.allergens ?? [],
        ),
      );
      for (const a of allergens)
        expect(recipeCompatibility(r, prefs({ allergens: [a] })).compatible).toBe(false);
    }
  });

  it('vegetarian excludes meat, fish and egg but keeps dairy', () => {
    const p = prefs({ diet: 'vegetarian' });
    expect(recipeCompatibility(recipe('chicken_curry'), p).compatible).toBe(false);
    expect(recipeCompatibility(recipe('egg_bhurji'), p).compatible).toBe(false);
    expect(recipeCompatibility(recipe('maple_salmon'), p).compatible).toBe(false);
    expect(recipeCompatibility(recipe('palak_paneer'), p).compatible).toBe(true);
  });

  it('eggetarian allows eggs; vegan excludes dairy', () => {
    expect(
      recipeCompatibility(recipe('egg_bhurji'), prefs({ diet: 'eggetarian' })).compatible,
    ).toBe(true);
    expect(recipeCompatibility(recipe('dal_tadka'), prefs({ diet: 'vegan' })).compatible).toBe(
      false,
    );
  });

  it('jain excludes onion, garlic and potato', () => {
    const p = prefs({ diet: 'jain' });
    expect(recipeCompatibility(recipe('dal_tadka'), p).compatible).toBe(false);
    expect(recipeCompatibility(recipe('jeera_rice'), p).compatible).toBe(true);
  });

  it('no beef excludes beef stock; halal flags meat for halal sourcing', () => {
    expect(
      recipeCompatibility(recipe('poutine'), prefs({ exclusions: ['no_beef'] })).compatible,
    ).toBe(false);
    const halal = recipeCompatibility(recipe('chicken_curry'), prefs({ exclusions: ['halal'] }));
    expect(halal.compatible).toBe(true);
    expect(halal.notes).toContain('halal_meat');
  });
});

describe('scaling and coverage (FR-07, FR-03)', () => {
  it('doubling the yield doubles every amount', () => {
    const r = recipe('dal_tadka');
    const doubled = scaleIngredients(r, r.servings * 2);
    doubled.forEach((ri, i) => expect(ri.amount).toBe(r.ingredients[i].amount * 2));
  });

  it('unknown quantity is "check amount", never "have"', () => {
    const c = coverageFor({ ingredientId: 'paneer', amount: 250, unit: 'g' }, [
      item('paneer', null, 'g'),
    ]);
    expect(c.status).toBe('check_amount');
  });

  it('a unit mismatch is "check amount", not a guessed conversion', () => {
    const c = coverageFor({ ingredientId: 'cumin', amount: 1, unit: 'tsp' }, [
      item('cumin', 50, 'g'),
    ]);
    expect(c.status).toBe('check_amount');
  });
});

describe('cooking deductions (FR-08)', () => {
  it('deducts known stock, keeps unknown stock unknown, and flags shortfalls', () => {
    const r = recipe('paneer_bhurji');
    const pantry = [item('paneer', 300, 'g'), item('onion', null, 'pcs'), item('tomato', 1, 'pcs')];
    const plan = planDeductions(r, r.servings, pantry);
    const by = (id: string) => plan.find((d) => d.ingredientId === id);
    expect(by('paneer')).toMatchObject({ status: 'deducted', before: 300, after: 50 });
    expect(by('onion')).toMatchObject({ status: 'verify_remaining', after: null });
    expect(by('tomato')).toMatchObject({ status: 'insufficient', before: 1, after: 0 });
    expect(by('salt')?.status).toBe('not_in_pantry');

    const next = applyDeductions(pantry, plan);
    expect(next.find((p) => p.ingredientId === 'paneer')?.quantity).toBe(50);
    expect(next.find((p) => p.ingredientId === 'onion')?.quantity).toBeNull();
  });

  it('a confirmed 0 skips the ingredient', () => {
    const r = recipe('paneer_bhurji');
    const pantry = [item('paneer', 300, 'g')];
    const plan = planDeductions(r, r.servings, pantry, { paneer: 0 });
    expect(plan.find((d) => d.ingredientId === 'paneer')?.status).toBe('skipped');
    expect(applyDeductions(pantry, plan)[0].quantity).toBe(300);
  });

  it('undo restores stock with a compensating change', () => {
    const r = recipe('jeera_rice');
    const pantry = pantryFor(r);
    const plan = planDeductions(r, r.servings, pantry);
    const restored = reverseDeductions(applyDeductions(pantry, plan), plan, 'now', () => 'new');
    expect(restored.map((p) => p.quantity)).toEqual(pantry.map((p) => p.quantity));
  });
});

describe('recommendations (FR-05)', () => {
  it('"use what we have" only returns fully covered recipes', () => {
    const pantry = pantryFor(recipe('jeera_rice')).map((p) => ({
      ...p,
      quantity: (p.quantity ?? 0) * 10,
    }));
    const recs = recommend({ prefs: prefs(), pantry, mode: 'use_what_we_have' });
    expect(recs.map((r) => r.recipe.id)).toEqual(['jeera_rice']);
  });

  it('returns an honest empty list when nothing fits', () => {
    expect(recommend({ prefs: prefs(), pantry: [], mode: 'use_what_we_have' })).toEqual([]);
  });

  it('never recommends an incompatible recipe, even when fully stocked', () => {
    const pantry = RECIPES.flatMap(pantryFor);
    const recs = recommend({
      prefs: prefs({ diet: 'vegetarian', allergens: ['milk'] }),
      pantry,
      mode: 'allow_missing',
    });
    for (const r of recs)
      expect(
        recipeCompatibility(r.recipe, prefs({ diet: 'vegetarian', allergens: ['milk'] }))
          .compatible,
      ).toBe(true);
    expect(recs.length).toBeGreaterThan(0);
    expect(recs.length).toBeLessThanOrEqual(5);
  });

  it('skipped recipes are left out', () => {
    const pantry = RECIPES.flatMap(pantryFor);
    const recs = recommend({
      prefs: prefs(),
      pantry,
      mode: 'allow_missing',
      skipped: ['dal_tadka'],
    });
    expect(recs.map((r) => r.recipe.id)).not.toContain('dal_tadka');
  });
});

describe('targets (FR-04)', () => {
  it('rejects negative and fractional values', () => {
    expect(
      validateTargets({ mode: 'custom', kcal: 2000, proteinG: -1, carbsG: 200, fatG: 60 }),
    ).toContain('negative');
    expect(
      validateTargets({ mode: 'custom', kcal: 2000.5, proteinG: 100, carbsG: 200, fatG: 60 }),
    ).toContain('not_whole');
  });

  it('skipping targets is always valid', () => {
    expect(
      validateTargets({ mode: 'none', kcal: null, proteinG: null, carbsG: null, fatG: null }),
    ).toEqual([]);
  });

  it('macro presets land close to the calorie goal (4/4/9)', () => {
    const g = gramsForSplit(2000, 'balanced');
    expect(Math.abs(kcalFromMacros(g.proteinG, g.carbsG, g.fatG) - 2000)).toBeLessThan(15);
  });
});
