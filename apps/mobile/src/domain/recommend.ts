import { getIngredient } from './catalog';
import { recipeCompatibility, type Compatibility } from './diet';
import { recipeCoverage, type IngredientCoverage } from './kitchen';
import { RECIPES } from './recipes';
import type { Cuisine, PantryItem, Preferences, Recipe } from './types';

export type RecommendMode = 'use_what_we_have' | 'allow_missing';

/** "Allow a few missing ingredients" means at most this many to buy. */
export const MAX_MISSING = 3;
export const MAX_RESULTS = 5;
const MAX_PER_CUISINE = 2;

export type Recommendation = {
  recipe: Recipe;
  servings: number;
  coverage: IngredientCoverage[];
  missing: IngredientCoverage[];
  checkAmount: IngredientCoverage[];
  /** Pantry ingredients this recipe uses, most distinctive first, for the "why" line. */
  uses: string[];
  cuisineMatch: boolean;
  compatibility: Compatibility;
  score: number;
};

export type RecommendInput = {
  prefs: Preferences;
  pantry: PantryItem[];
  mode: RecommendMode;
  skipped?: string[];
  cuisine?: Cuisine | null;
  recipes?: Recipe[];
};

function evaluate(recipe: Recipe, prefs: Preferences, pantry: PantryItem[]): Recommendation | null {
  const compatibility = recipeCompatibility(recipe, prefs);
  // Hard exclusions: an incompatible recipe is never a candidate (FR-05).
  if (!compatibility.compatible) return null;
  const servings = Math.max(1, prefs.householdSize);
  const coverage = recipeCoverage(recipe, servings, pantry);
  const missing = coverage.filter((c) => c.status === 'missing' || c.status === 'short');
  const checkAmount = coverage.filter((c) => c.status === 'check_amount');
  const have = coverage.length - missing.length;
  const uses = coverage
    .filter((c) => c.status !== 'missing' && !getIngredient(c.ingredientId).staple)
    .map((c) => c.ingredientId);
  const cuisineMatch = prefs.cuisines.includes(recipe.cuisine);
  const spiceOver = Math.max(0, recipe.spice - prefs.spice);
  const score =
    (have / coverage.length) * 100 +
    (cuisineMatch ? 15 : 0) -
    spiceOver * 20 -
    checkAmount.length * 2;
  return {
    recipe,
    servings,
    coverage,
    missing,
    checkAmount,
    uses,
    cuisineMatch,
    compatibility,
    score,
  };
}

/** Deterministic ranking: up to 5 diverse, compatible recipes, or an honest empty list. */
export function recommend({
  prefs,
  pantry,
  mode,
  skipped = [],
  cuisine = null,
  recipes = RECIPES,
}: RecommendInput): Recommendation[] {
  const allowed = mode === 'use_what_we_have' ? 0 : MAX_MISSING;
  const ranked = recipes
    .filter((r) => !skipped.includes(r.id) && (cuisine === null || r.cuisine === cuisine))
    .map((r) => evaluate(r, prefs, pantry))
    .filter((r): r is Recommendation => r !== null && r.missing.length <= allowed)
    .sort((a, b) => b.score - a.score || a.recipe.name.localeCompare(b.recipe.name));

  // Prefer variety across cuisines, then fill any remaining slots by score.
  const picked: Recommendation[] = [];
  const perCuisine = new Map<Cuisine, number>();
  for (const r of ranked) {
    if (picked.length === MAX_RESULTS) break;
    const count = perCuisine.get(r.recipe.cuisine) ?? 0;
    if (cuisine === null && count >= MAX_PER_CUISINE) continue;
    picked.push(r);
    perCuisine.set(r.recipe.cuisine, count + 1);
  }
  for (const r of ranked) {
    if (picked.length === MAX_RESULTS) break;
    if (!picked.includes(r)) picked.push(r);
  }
  return picked.sort((a, b) => b.score - a.score);
}
