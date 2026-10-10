import { getIngredient } from './catalog';
import type {
  Allergen,
  DietPattern,
  DietTag,
  Exclusion,
  Ingredient,
  Preferences,
  Recipe,
} from './types';

const ANIMAL_FLESH: DietTag[] = ['beef', 'pork', 'poultry', 'fish', 'shellfish'];

/** Tags each diet pattern rules out. Deterministic and never overridden by ranking or AI. */
export const DIET_EXCLUDES: Record<DietPattern, DietTag[]> = {
  none: [],
  vegetarian: [...ANIMAL_FLESH, 'egg'],
  eggetarian: ANIMAL_FLESH,
  vegan: [...ANIMAL_FLESH, 'egg', 'dairy', 'honey'],
  // Jain diets also avoid root vegetables such as onion, garlic, ginger and potato.
  jain: [...ANIMAL_FLESH, 'egg', 'honey', 'root_veg'],
  pescatarian: ['beef', 'pork', 'poultry'],
};

const EXCLUSION_TAGS: Record<Exclusion, DietTag[]> = {
  no_beef: ['beef'],
  no_pork: ['pork'],
  halal: ['pork'],
};

export type BlockReason =
  | { kind: 'allergen'; allergen: Allergen; ingredientId: string }
  | { kind: 'diet'; tag: DietTag; ingredientId: string };

export type Compatibility = {
  compatible: boolean;
  blocked: BlockReason[];
  /** Conditions the cook must meet, e.g. halal-certified meat. Shown, never silently assumed. */
  notes: ('halal_meat' | 'check_labels')[];
};

export function excludedTags(prefs: Pick<Preferences, 'diet' | 'exclusions'>): Set<DietTag> {
  return new Set([
    ...DIET_EXCLUDES[prefs.diet],
    ...prefs.exclusions.flatMap((e) => EXCLUSION_TAGS[e]),
  ]);
}

export function ingredientBlocks(
  ingredient: Ingredient,
  prefs: Pick<Preferences, 'diet' | 'exclusions' | 'allergens'>,
): BlockReason[] {
  const tags = excludedTags(prefs);
  const allergens = new Set(prefs.allergens);
  return [
    ...ingredient.allergens
      .filter((a) => allergens.has(a))
      .map((a): BlockReason => ({ kind: 'allergen', allergen: a, ingredientId: ingredient.id })),
    ...ingredient.tags
      .filter((t) => tags.has(t))
      .map((t): BlockReason => ({ kind: 'diet', tag: t, ingredientId: ingredient.id })),
  ];
}

export function recipeCompatibility(
  recipe: Recipe,
  prefs: Pick<Preferences, 'diet' | 'exclusions' | 'allergens'>,
): Compatibility {
  const ingredients = recipe.ingredients.map((ri) => getIngredient(ri.ingredientId));
  const blocked = ingredients.flatMap((i) => ingredientBlocks(i, prefs));
  const notes: Compatibility['notes'] = [];
  const hasMeat = ingredients.some((i) => i.tags.some((t) => t === 'beef' || t === 'poultry'));
  if (prefs.exclusions.includes('halal') && hasMeat) notes.push('halal_meat');
  // Packaged foods can carry allergens the starter catalog does not model.
  if (prefs.allergens.length > 0 && ingredients.some((i) => i.category === 'pantry')) {
    notes.push('check_labels');
  }
  return { compatible: blocked.length === 0, blocked, notes };
}
