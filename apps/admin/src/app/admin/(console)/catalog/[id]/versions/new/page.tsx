import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { ProblemAlert } from '@/components/Alerts';
import { RoleRequired } from '@/components/RoleRequired';
import { seg } from '@/lib/api';
import { loadRights, loadVersionForEditor } from '@/lib/catalog-data';
import { getStaffRoles, hasRole, isUuid, staffApi } from '@/lib/staff';
import type { AdminRecipeOut } from '@/lib/types';

import { createRightsAction, createVersionAction, searchIngredientsAction } from '../../../actions';
import { NewRightsForm } from '../../../NewRightsForm';
import { VersionEditor, type EditorInitial } from '../../../VersionEditor';

export const metadata: Metadata = { title: 'New recipe version' };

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
  // Prefill from the latest version, draft or published, with its real food states.
  const latest = recipe.data.versions.at(-1);
  const [prefill, rights] = await Promise.all([
    latest ? loadVersionForEditor(latest.id) : Promise.resolve(null),
    loadRights(),
  ]);
  const v = prefill?.ok ? prefill.data.version : null;
  const initial: EditorInitial = v
    ? {
        title: v.title,
        summary: v.summary ?? '',
        emoji: v.emoji ?? '',
        cuisine: v.cuisine,
        meal_types: v.meal_types ?? [],
        categories: v.categories ?? [],
        equipment: v.equipment ?? [],
        steps: v.steps,
        yield_servings: v.yield_servings,
        time_minutes: v.time_minutes,
        spice: v.spice ?? 0,
        nutrition_assumptions: v.nutrition_assumptions ?? [],
        rights_id: v.rights_id ?? null,
        lines: prefill?.ok ? prefill.data.lines : [],
      }
    : {};

  return (
    <div className="stack">
      <p>
        <Link href={`/admin/catalog/${seg(id)}`}>← {recipe.data.slug}</Link>
      </p>
      <h1>New version of {recipe.data.slug}</h1>
      <p className="muted prose">
        {v
          ? `Prefilled from v${v.version_number} (${v.review_state}). Saving creates v${recipe.data.versions.length + 1} as a new draft; v${v.version_number} is unchanged.`
          : 'This recipe has no versions to copy, so the form starts empty.'}
      </p>
      {prefill && !prefill.ok ? (
        <ProblemAlert problem={prefill.problem} context="Couldn't load the latest version" />
      ) : null}
      <VersionEditor
        mode="version"
        recipeId={id}
        initial={initial}
        action={createVersionAction}
        searchIngredients={searchIngredientsAction}
        rights={rights}
      />
      <NewRightsForm action={createRightsAction} />
    </div>
  );
}
