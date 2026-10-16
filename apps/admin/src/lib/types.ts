/**
 * API types come from the generated client (AGENTS.md: generate from OpenAPI, never hand-edit).
 * Type-only imports: nothing from the client runtime ends up in the bundle.
 */
export type {
  AdminRecipeSummary,
  FoodHit as AdminFoodHit,
  RightsIn,
  RightsOut,
  VersionDetail,
  AdminRecipeOut,
  ConversionOut,
  FoodOut,
  IngredientDetail,
  IngredientOut,
  MappingOut,
  Nutrition,
  PublishCheck,
  RecipeDetail,
  RecipeSummary,
  StaffMemberOut,
  VersionIn,
  VersionOut,
  ActionBrief as ModerationActionBrief,
  ActionIn as ModerationActionIn,
  CaseAuditEntry as ModerationAuditEntry,
  CaseDetail as ModerationCaseDetail,
  CaseOut as ModerationCase,
  ReportBrief as ModerationReport,
} from 'api-client';

export const UNITS = ['g', 'ml', 'pcs', 'tbsp', 'tsp', 'cup'] as const;
export const CUISINES = ['indian', 'american', 'canadian'] as const;
export const MEAL_TYPES = ['breakfast', 'lunch', 'dinner', 'snack'] as const;
export const RECIPE_STATUSES = ['draft', 'in_review', 'published', 'withdrawn'] as const;
export const MAPPING_STATUSES = ['proposed', 'reviewed', 'rejected', 'superseded'] as const;

/** Nutrient order and units, matching services/api nutrition/rounding.py. */
export const NUTRIENTS: { code: string; label: string; unit: string }[] = [
  { code: 'energy_kcal', label: 'Energy', unit: 'kcal' },
  { code: 'protein_g', label: 'Protein', unit: 'g' },
  { code: 'carb_g', label: 'Carbohydrate', unit: 'g' },
  { code: 'fat_g', label: 'Fat', unit: 'g' },
  { code: 'fibre_g', label: 'Fibre', unit: 'g' },
  { code: 'sugars_g', label: 'Sugars', unit: 'g' },
  { code: 'sat_fat_g', label: 'Saturated fat', unit: 'g' },
  { code: 'sodium_mg', label: 'Sodium', unit: 'mg' },
];
