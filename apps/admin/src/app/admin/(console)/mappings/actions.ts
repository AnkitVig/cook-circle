'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import { query, seg } from '@/lib/api';
import type { ActionResult } from '@/lib/form-state';
import { idempotencyKey, isUuid, problemMessage, requireRole, staffApi } from '@/lib/staff';
import type { AdminFoodHit, IngredientOut, MappingOut } from '@/lib/types';
import { UNITS } from '@/lib/types';

const NO_KEY = { error: 'This form expired. Reload the page and try again.' };

export type FoodHit = {
  id: string;
  description: string;
  source: string;
  kcalPer100g: string | null;
  reviewedMappings: number;
};
export type IngredientPick = { id: string; name: string; slug: string };

/** Food search for re-pointing: every imported food, mapped or not (GET /v1/admin/foods). */
export async function searchFoodsAction(q: string): Promise<FoodHit[]> {
  if (await requireRole('nutrition_reviewer')) return [];
  const term = String(q ?? '')
    .trim()
    .slice(0, 80);
  if (term.length < 2) return [];
  const result = await staffApi<AdminFoodHit[]>(`/v1/admin/foods${query({ q: term, limit: 20 })}`);
  if (!result.ok) return [];
  return result.data.map((f) => ({
    id: f.id,
    description: f.description,
    source: `${f.provider} ${f.data_version} · ${f.food_state}`,
    kcalPer100g:
      f.kcal_per_100g === null || f.kcal_per_100g === undefined
        ? null
        : String(Math.round(Number(f.kcal_per_100g))),
    reviewedMappings: f.reviewed_mappings,
  }));
}

/** Ingredient picker for the conversions editor. */
export async function searchIngredientsForReviewAction(q: string): Promise<IngredientPick[]> {
  if (await requireRole('nutrition_reviewer')) return [];
  const term = String(q ?? '')
    .trim()
    .slice(0, 60);
  if (!term) return [];
  const result = await staffApi<IngredientOut[]>(`/v1/ingredients${query({ q: term, limit: 10 })}`);
  if (!result.ok) return [];
  return result.data.map((i) => ({ id: i.id, name: i.name, slug: i.slug }));
}

async function decide(kind: 'approve' | 'reject', fd: FormData): Promise<ActionResult> {
  const denied = await requireRole('nutrition_reviewer');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const mappingId = fd.get('mapping_id');
  const note = String(fd.get('note') ?? '').trim();
  if (!isUuid(mappingId)) return { error: 'Unknown mapping.' };
  if (note.length > 500) return { error: 'Note must be at most 500 characters.' };
  if (kind === 'reject' && note.length < 3) return { error: 'Say why you are rejecting it.' };
  const result = await staffApi<MappingOut>(`/v1/admin/mappings/${seg(mappingId)}/${kind}`, {
    method: 'POST',
    body: { note: note || null },
    idempotencyKey: key,
  });
  if (!result.ok) return { error: problemMessage(result.problem) };
  revalidatePath('/admin/mappings');
  // The card leaves the proposed queue, so confirm at page level.
  redirect(
    `/admin/mappings?status=proposed&notice=${kind === 'approve' ? 'approved' : 'rejected'}`,
  );
}

/** One action for both buttons, so the form always shows the latest result. */
export async function decideMappingAction(
  _prev: ActionResult,
  fd: FormData,
): Promise<ActionResult> {
  const decision = fd.get('decision');
  if (decision !== 'approve' && decision !== 'reject')
    return { error: 'Choose approve or reject.' };
  return decide(decision, fd);
}

export async function repointMappingAction(
  _prev: ActionResult,
  fd: FormData,
): Promise<ActionResult> {
  const denied = await requireRole('nutrition_reviewer');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const mappingId = fd.get('mapping_id');
  const foodId = String(fd.get('food_source_id') ?? '').trim();
  const note = String(fd.get('note') ?? '').trim();
  if (!isUuid(mappingId)) return { error: 'Unknown mapping.' };
  if (!isUuid(foodId)) return { error: 'Choose a food (or paste its ID).' };
  if (note.length < 3 || note.length > 500) return { error: 'Give a reason (3–500 characters).' };
  const result = await staffApi<MappingOut>(`/v1/admin/mappings/${seg(mappingId)}/repoint`, {
    method: 'POST',
    body: { food_source_id: foodId, note },
    idempotencyKey: key,
  });
  if (!result.ok) return { error: problemMessage(result.problem) };
  revalidatePath('/admin/mappings');
  // The old mapping is superseded and its card is replaced, so confirm at page level.
  redirect('/admin/mappings?status=reviewed&notice=repointed');
}

const DECIMAL_RE = /^\d{1,8}(\.\d{1,4})?$/;

/** PUT /v1/admin/ingredients/{id}/conversions/{unit} (idempotent by nature, no key needed). */
export async function setConversionAction(
  _prev: ActionResult,
  fd: FormData,
): Promise<ActionResult> {
  const denied = await requireRole('nutrition_reviewer');
  if (denied) return denied;
  const ingredientId = fd.get('ingredient_id');
  const unit = String(fd.get('unit') ?? '');
  const grams = String(fd.get('grams') ?? '').trim();
  const edible = String(fd.get('edible_fraction') ?? '').trim() || '1';
  const foodState = String(fd.get('food_state') ?? '').trim() || 'raw';
  const source = String(fd.get('source') ?? '').trim();
  if (!isUuid(ingredientId)) return { error: 'Choose an ingredient.' };
  if (!(UNITS as readonly string[]).includes(unit)) return { error: 'Choose a unit.' };
  if (!DECIMAL_RE.test(grams) || Number(grams) <= 0) {
    return { error: 'Grams must be a positive number (up to 4 decimals).' };
  }
  if (!/^(0(\.\d{1,3})?|1(\.0{1,3})?)$/.test(edible) || Number(edible) <= 0) {
    return { error: 'Edible fraction must be above 0 and at most 1.' };
  }
  if (!/^[a-z_]{2,30}$/.test(foodState)) return { error: 'Food state must be lowercase words.' };
  if (source.length < 3 || source.length > 200) {
    return { error: 'Cite a source for the conversion (3–200 characters).' };
  }
  const result = await staffApi(
    `/v1/admin/ingredients/${seg(ingredientId)}/conversions/${seg(unit)}`,
    {
      method: 'PUT',
      body: { grams, edible_fraction: edible, food_state: foodState, source },
    },
  );
  if (!result.ok) return { error: problemMessage(result.problem) };
  revalidatePath('/admin/mappings/conversions');
  return { ok: true, message: `Saved: 1 ${unit} (${foodState}) = ${grams} g.` };
}
