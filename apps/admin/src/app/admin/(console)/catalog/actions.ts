'use server';

import { revalidatePath, revalidateTag } from 'next/cache';
import { redirect } from 'next/navigation';

import { query, seg } from '@/lib/api';
import { blockerText } from '@/lib/catalog-text';
import { RECIPES_TAG, recipeTag } from '@/lib/public-recipe';
import type { ActionResult } from '@/lib/form-state';
import { idempotencyKey, isUuid, problemMessage, requireRole, staffApi } from '@/lib/staff';
import type { AdminRecipeOut, IngredientOut, VersionOut } from '@/lib/types';
import { parseVersion } from '@/lib/version-form';

const NO_KEY = { error: 'This form expired. Reload the page and try again.' };
const SLUG_RE = /^[a-z0-9_-]{2,80}$/;

export type IngredientHit = {
  id: string;
  name: string;
  slug: string;
  default_unit: string;
  matched_alias: string | null;
  review_status: string;
};

/** Typeahead for the version editor (GET /v1/ingredients, aliases included). */
export async function searchIngredientsAction(q: string): Promise<IngredientHit[]> {
  if (await requireRole('editor')) return [];
  const term = String(q ?? '')
    .trim()
    .slice(0, 60);
  if (!term) return [];
  const result = await staffApi<IngredientOut[]>(`/v1/ingredients${query({ q: term, limit: 10 })}`);
  if (!result.ok) return [];
  return result.data.map((i) => ({
    id: i.id,
    name: i.name,
    slug: i.slug,
    default_unit: i.default_unit,
    matched_alias: i.matched_alias ?? null,
    review_status: i.review_status,
  }));
}

export async function createRecipeAction(_prev: ActionResult, fd: FormData): Promise<ActionResult> {
  const denied = await requireRole('editor');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const slug = String(fd.get('slug') ?? '').trim();
  if (!SLUG_RE.test(slug)) {
    return { error: 'Slug: 2–80 lowercase letters, digits, hyphens or underscores.' };
  }
  const version = parseVersion(fd);
  if (!version.ok) return { error: version.error };
  const result = await staffApi<AdminRecipeOut>('/v1/admin/recipes', {
    method: 'POST',
    body: { slug, version: version.value },
    idempotencyKey: key,
  });
  if (!result.ok) return { error: problemMessage(result.problem) };
  redirect(`/admin/catalog/${seg(result.data.id)}`);
}

export async function createVersionAction(
  _prev: ActionResult,
  fd: FormData,
): Promise<ActionResult> {
  const denied = await requireRole('editor');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const recipeId = fd.get('recipe_id');
  if (!isUuid(recipeId)) return { error: 'Unknown recipe.' };
  const version = parseVersion(fd);
  if (!version.ok) return { error: version.error };
  const result = await staffApi<AdminRecipeOut>(`/v1/admin/recipes/${seg(recipeId)}/versions`, {
    method: 'POST',
    body: version.value,
    idempotencyKey: key,
  });
  if (!result.ok) return { error: problemMessage(result.problem) };
  const latest = result.data.versions.at(-1);
  redirect(`/admin/catalog/${seg(recipeId)}${latest ? `?version=${seg(latest.id)}` : ''}`);
}

export async function reviewVersionAction(
  _prev: ActionResult,
  fd: FormData,
): Promise<ActionResult> {
  const denied = await requireRole('editor');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const recipeId = fd.get('recipe_id');
  const versionId = fd.get('version_id');
  const decision = fd.get('decision');
  const note = String(fd.get('note') ?? '').trim();
  if (!isUuid(recipeId) || !isUuid(versionId)) return { error: 'Unknown version.' };
  if (decision !== 'reviewed' && decision !== 'rejected') return { error: 'Choose a decision.' };
  if (note.length > 500) return { error: 'Note must be at most 500 characters.' };
  const result = await staffApi<VersionOut>(`/v1/admin/recipe-versions/${seg(versionId)}/review`, {
    method: 'POST',
    body: { decision, note: note || null },
    idempotencyKey: key,
  });
  if (!result.ok) return { error: problemMessage(result.problem) };
  revalidatePath(`/admin/catalog/${recipeId}`);
  return { ok: true, message: `Version ${result.data.version_number} marked ${decision}.` };
}

export async function publishAction(_prev: ActionResult, fd: FormData): Promise<ActionResult> {
  const denied = await requireRole('editor');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const recipeId = fd.get('recipe_id');
  const versionId = fd.get('version_id');
  if (!isUuid(recipeId) || !isUuid(versionId)) return { error: 'Unknown version.' };
  const allowPartial = fd.get('allow_partial_nutrition') === 'yes';
  const result = await staffApi<AdminRecipeOut>(`/v1/admin/recipes/${seg(recipeId)}/publish`, {
    method: 'POST',
    body: { version_id: versionId, allow_partial_nutrition: allowPartial },
    idempotencyKey: key,
  });
  if (!result.ok) {
    if (result.problem.blockers?.length) {
      return {
        error: `${result.problem.title}: ${result.problem.blockers.map(blockerText).join('; ')}.`,
      };
    }
    return { error: problemMessage(result.problem) };
  }
  revalidatePath(`/admin/catalog/${recipeId}`);
  revalidatePath('/admin/catalog');
  invalidatePublic(result.data.slug);
  return { ok: true, message: 'Published. The version and its nutrition snapshot are now frozen.' };
}

export async function withdrawAction(_prev: ActionResult, fd: FormData): Promise<ActionResult> {
  const denied = await requireRole('editor');
  if (denied) return denied;
  const key = idempotencyKey(fd);
  if (!key) return NO_KEY;
  const recipeId = fd.get('recipe_id');
  const reason = String(fd.get('reason') ?? '').trim();
  if (!isUuid(recipeId)) return { error: 'Unknown recipe.' };
  if (reason.length < 3 || reason.length > 500)
    return { error: 'Give a reason (3–500 characters).' };
  const result = await staffApi<AdminRecipeOut>(`/v1/admin/recipes/${seg(recipeId)}/withdraw`, {
    method: 'POST',
    body: { reason },
    idempotencyKey: key,
  });
  if (!result.ok) return { error: problemMessage(result.problem) };
  revalidatePath(`/admin/catalog/${recipeId}`);
  revalidatePath('/admin/catalog');
  invalidatePublic(result.data.slug);
  return {
    ok: true,
    message: 'Withdrawn. It no longer appears in recommendations or share links.',
  };
}

/** Public /r pages, OG images and the sitemap must reflect publish/withdraw at once. */
function invalidatePublic(slug: string) {
  revalidateTag(recipeTag(slug), { expire: 0 });
  revalidateTag(RECIPES_TAG, { expire: 0 });
}
