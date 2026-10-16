import 'server-only';

import { cache } from 'react';

import { apiRequest, seg, type ApiResult } from '@/lib/api';
import type { RecipeDetail, RecipeSummary } from '@/lib/types';

export const SLUG_RE = /^[a-z0-9_-]{2,80}$/;

/** Public pages are anonymous and cache API reads briefly (no user data is involved). */
const REVALIDATE_SECONDS = 300;

/** Anonymous recipe detail (published only; 404 unknown, 410 withdrawn). Deduped per request. */
export const getPublicRecipe = cache(async (slug: string): Promise<ApiResult<RecipeDetail>> => {
  if (!SLUG_RE.test(slug)) {
    return { ok: false, problem: { status: 404, title: 'Recipe not found' } };
  }
  return apiRequest<RecipeDetail>(`/v1/recipes/${seg(slug)}`, {
    revalidate: REVALIDATE_SECONDS,
    tags: [recipeTag(slug), RECIPES_TAG],
  });
});

/** Cache tags; publish/withdraw invalidate them immediately (catalog/actions.ts). */
export const RECIPES_TAG = 'public-recipes';
export function recipeTag(slug: string): string {
  return `recipe:${slug}`;
}

export async function listPublishedRecipes(): Promise<RecipeSummary[]> {
  const result = await apiRequest<RecipeSummary[]>('/v1/recipes', {
    revalidate: REVALIDATE_SECONDS,
    tags: [RECIPES_TAG],
  });
  return result.ok ? result.data : [];
}

/** Recipe nutrition is shown publicly only when complete (Part 1d; constitution III). */
export function completeNutrition(recipe: RecipeDetail) {
  return recipe.nutrition?.status === 'complete' ? recipe.nutrition : null;
}

/** "45 min" / "1 h 15 min". */
export function formatMinutes(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

/** Custom-scheme link into the app's recipe screen (apps/mobile/src/app/recipe/[id].tsx). */
export function appDeepLink(slug: string): string {
  return `cookcircle://recipe/${encodeURIComponent(slug)}`;
}
