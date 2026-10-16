import 'server-only';

import type { ApiResult } from '@/lib/api';
import { seg } from '@/lib/api';
import { staffApi } from '@/lib/staff';
import type { IngredientOut, RightsOut, VersionDetail } from '@/lib/types';

/** Content rights records for the editor's picker ([] if they can't be loaded). */
export async function loadRights(): Promise<RightsOut[]> {
  const result = await staffApi<RightsOut[]>('/v1/admin/content-rights');
  return result.ok ? result.data : [];
}

export type PrefillLine = {
  ingredient_id: string;
  name: string;
  amount: string;
  unit: string;
  food_state: string;
  optional: boolean;
  preparation_note: string;
};

/**
 * Full content of a version (drafts included) for the editor, with ingredient names looked up
 * per distinct ingredient (the version endpoint returns ids only).
 */
export async function loadVersionForEditor(
  versionId: string,
): Promise<ApiResult<{ version: VersionDetail; lines: PrefillLine[] }>> {
  const result = await staffApi<VersionDetail>(`/v1/admin/recipe-versions/${seg(versionId)}`);
  if (!result.ok) return result;
  const ids = [...new Set(result.data.ingredients.map((l) => l.ingredient_id))];
  const names = new Map<string, string>();
  await Promise.all(
    ids.map(async (id) => {
      const ing = await staffApi<IngredientOut>(`/v1/ingredients/${seg(id)}`);
      names.set(id, ing.ok ? ing.data.name : `Unknown ingredient ${id.slice(0, 8)}`);
    }),
  );
  return {
    ok: true,
    status: 200,
    data: {
      version: result.data,
      lines: result.data.ingredients.map((l) => ({
        ingredient_id: l.ingredient_id,
        name: names.get(l.ingredient_id) ?? l.ingredient_id,
        amount: l.amount === null || l.amount === undefined ? '' : String(l.amount),
        unit: l.unit,
        food_state: l.food_state ?? 'raw',
        optional: Boolean(l.optional),
        preparation_note: l.preparation_note ?? '',
      })),
    },
  };
}
