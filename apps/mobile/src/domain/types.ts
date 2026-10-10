export type Cuisine = 'indian' | 'american' | 'canadian';

export type Unit = 'g' | 'ml' | 'pcs' | 'tbsp' | 'tsp';

export type IngredientCategory =
  'produce' | 'dairy_eggs' | 'protein' | 'grains' | 'pulses' | 'spices' | 'pantry' | 'staples';

/** Health Canada priority allergens that appear in the starter catalog. */
export type Allergen =
  | 'peanut'
  | 'tree_nut'
  | 'milk'
  | 'egg'
  | 'wheat'
  | 'soy'
  | 'fish'
  | 'shellfish'
  | 'sesame'
  | 'mustard';

/** Facts about an ingredient that diet patterns and exclusions are checked against. */
export type DietTag =
  'beef' | 'pork' | 'poultry' | 'fish' | 'shellfish' | 'egg' | 'dairy' | 'honey' | 'root_veg';

export type Ingredient = {
  id: string;
  name: string;
  /** Other names people search for, e.g. "jeera" for cumin. */
  aliases: string[];
  emoji: string;
  category: IngredientCategory;
  cuisines: Cuisine[];
  allergens: Allergen[];
  tags: DietTag[];
  defaultUnit: Unit;
  /** Oil, salt and spices must be confirmed as staples, never assumed (FR-03). */
  staple?: boolean;
};

export type RecipeIngredient = {
  ingredientId: string;
  amount: number;
  unit: Unit;
};

export type Recipe = {
  id: string;
  name: string;
  emoji: string;
  cuisine: Cuisine;
  minutes: number;
  servings: number;
  /** 0 mild, 1 medium, 2 hot. */
  spice: 0 | 1 | 2;
  ingredients: RecipeIngredient[];
  steps: string[];
};

export type DietPattern = 'none' | 'vegetarian' | 'eggetarian' | 'vegan' | 'jain' | 'pescatarian';

export type Exclusion = 'no_beef' | 'no_pork' | 'halal';

export type SpiceLevel = 0 | 1 | 2;

export type Preferences = {
  cuisines: Cuisine[];
  householdSize: number;
  diet: DietPattern;
  exclusions: Exclusion[];
  allergens: Allergen[];
  spice: SpiceLevel;
};

export type TargetMode = 'none' | 'more_protein' | 'custom';

export type Targets = {
  mode: TargetMode;
  kcal: number | null;
  proteinG: number | null;
  carbsG: number | null;
  fatG: number | null;
  /** Targets are versioned by effective date so later changes never rewrite history (FR-04). */
  effectiveFrom: string;
};

export type PantryItem = {
  id: string;
  ingredientId: string;
  /** null means "I have this; amount unknown" and must stay unknown (FR-03). */
  quantity: number | null;
  unit: Unit;
  addedAt: string;
};

export type Deduction = {
  ingredientId: string;
  pantryItemId: string | null;
  used: number;
  unit: Unit;
  before: number | null;
  after: number | null;
  status: 'deducted' | 'insufficient' | 'verify_remaining' | 'not_in_pantry' | 'skipped';
};

export type CookEvent = {
  id: string;
  recipeId: string;
  servingsMade: number;
  cookedAt: string;
  deductions: Deduction[];
  undoneAt: string | null;
};
