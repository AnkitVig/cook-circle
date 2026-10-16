import type { Metadata } from 'next';
import Link from 'next/link';

import { RoleRequired } from '@/components/RoleRequired';
import { loadRights } from '@/lib/catalog-data';
import { getStaffRoles, hasRole } from '@/lib/staff';

import { createRecipeAction, createRightsAction, searchIngredientsAction } from '../actions';
import { NewRightsForm } from '../NewRightsForm';
import { VersionEditor } from '../VersionEditor';

export const metadata: Metadata = { title: 'New draft recipe' };

export default async function NewRecipePage() {
  if (!hasRole(await getStaffRoles(), 'editor')) {
    return <RoleRequired role="editor" what="create recipes" />;
  }
  const rights = await loadRights();
  return (
    <div className="stack">
      <p>
        <Link href="/admin/catalog">← Catalog</Link>
      </p>
      <h1>New draft recipe</h1>
      <p className="muted prose">
        A new recipe starts as an unpublished draft (version 1). It needs review, content rights and
        nutrition mapping coverage before it can be published.
      </p>
      <VersionEditor
        mode="create"
        initial={{}}
        action={createRecipeAction}
        searchIngredients={searchIngredientsAction}
        rights={rights}
      />
      <NewRightsForm action={createRightsAction} />
    </div>
  );
}
