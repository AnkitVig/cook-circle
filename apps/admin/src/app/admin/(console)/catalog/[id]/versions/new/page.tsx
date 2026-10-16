import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { ProblemAlert } from '@/components/Alerts';
import { RoleRequired } from '@/components/RoleRequired';
import { seg } from '@/lib/api';
import { getStaffRoles, hasRole, isUuid, staffApi } from '@/lib/staff';
import type { AdminRecipeOut, RecipeDetail } from '@/lib/types';

import { createVersionAction, searchIngredientsAction } from '../../../actions';
import { VersionEditor, type EditorInitial } from '../../../VersionEditor';

export const metadata: Metadata = { title: 'New recipe version' };

function fromDetail(d: RecipeDetail): EditorInitial {
  return {
    title: d.title,
    summary: d.summary ?? '',
    emoji: d.emoji ?? '',
    cuisine: d.cuisine,
    meal_types: d.meal_types,
    categories: d.categories,
    equipment: d.equipment,
    steps: d.steps,
    yield_servings: d.yield_servings,
    time_minutes: d.time_minutes,
    spice: d.spice,
    nutrition_assumptions: d.nutrition?.assumptions ?? [],
    lines: d.ingredients.map((i) => ({
      ingredient_id: i.ingredient_id,
      name: i.name,
      amount: i.amount ?? '',
      unit: i.unit,
      food_state: 'raw',
      optional: i.optional,
      preparation_note: i.preparation_note ?? '',
    })),
  };
}

export default async function NewVersionPage({
  params,
}: PageProps<'/admin/catalog/[id]/versions/new'>) {
  if (!hasRole(await getStaffRoles(), 'editor')) {
    return <RoleRequired role="editor" what="edit the recipe catalog" />;
  }
  const { id } = await params;
  if (!isUuid(id)) notFound();

  const recipe = await staffApi<AdminRecipeOut>(`/v1/admin/recipes/${seg(id)}`);
  if (!recipe.ok) {
    return <ProblemAlert problem={recipe.problem} context="Couldn't load this recipe" />;
  }
  // The admin API returns version metadata only; the current version's full content comes
  // from the catalog detail (staff may preview). Draft-only recipes start from a blank form.
  const detail = recipe.data.current_version_id
    ? await staffApi<RecipeDetail>(`/v1/recipes/${seg(id)}`)
    : null;
  const initial: EditorInitial = detail?.ok
    ? fromDetail(detail.data)
    : { title: recipe.data.versions.at(-1)?.title };

  return (
    <div className="stack">
      <p>
        <Link href={`/admin/catalog/${seg(id)}`}>← {recipe.data.slug}</Link>
      </p>
      <h1>New version of {recipe.data.slug}</h1>
      <p className="muted prose">
        {detail?.ok
          ? `Prefilled from the current version (v${detail.data.version_number}). Food states default to “raw”; check them, and re-enter the content rights ID.`
          : 'This recipe has no published version to copy, so the form starts empty.'}
      </p>
      {detail && !detail.ok ? (
        <ProblemAlert problem={detail.problem} context="Couldn't load the current version" />
      ) : null}
      <VersionEditor
        mode="version"
        recipeId={id}
        initial={initial}
        action={createVersionAction}
        searchIngredients={searchIngredientsAction}
      />
    </div>
  );
}
