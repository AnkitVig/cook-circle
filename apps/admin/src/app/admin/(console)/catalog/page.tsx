import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { ProblemAlert } from '@/components/Alerts';
import { NutritionStatusBadge } from '@/components/NutritionPanel';
import { RoleRequired } from '@/components/RoleRequired';
import { SubmitButton } from '@/components/SubmitButton';
import { seg } from '@/lib/api';
import { getStaffRoles, hasRole, isUuid, staffApi } from '@/lib/staff';
import type { RecipeSummary } from '@/lib/types';

export const metadata: Metadata = { title: 'Catalog' };

async function openRecipe(fd: FormData) {
  'use server';
  const id = String(fd.get('recipe_id') ?? '').trim();
  redirect(isUuid(id) ? `/admin/catalog/${seg(id)}` : '/admin/catalog?bad_id=1');
}

export default async function CatalogPage({ searchParams }: PageProps<'/admin/catalog'>) {
  if (!hasRole(await getStaffRoles(), 'editor')) {
    return <RoleRequired role="editor" what="edit the recipe catalog" />;
  }
  const badId = (await searchParams).bad_id === '1';
  const result = await staffApi<RecipeSummary[]>('/v1/recipes');

  return (
    <div className="stack">
      <div className="switch-row__head">
        <h1>Catalog</h1>
        <span className="nav__spacer" />
        <Link className="button" href="/admin/catalog/new">
          New draft recipe
        </Link>
      </div>

      <form action={openRecipe} className="card actions" aria-label="Open a recipe by ID">
        <div className="field grow">
          <label htmlFor="open-id">Open a recipe by ID (drafts included)</label>
          <input
            id="open-id"
            name="recipe_id"
            type="text"
            className="mono"
            autoComplete="off"
            required
            aria-invalid={badId || undefined}
            aria-describedby="open-id-hint"
          />
          <span id="open-id-hint" className="hint">
            {badId
              ? 'That isn’t a valid recipe ID (UUID).'
              : 'The list below shows published recipes only; the API has no draft listing yet.'}
          </span>
        </div>
        <SubmitButton variant="secondary">Open</SubmitButton>
      </form>

      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="Couldn't load recipes" />
      ) : result.data.length === 0 ? (
        <p className="muted">No published recipes yet.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <caption>Published recipes ({result.data.length})</caption>
            <thead>
              <tr>
                <th scope="col">Recipe</th>
                <th scope="col">Status</th>
                <th scope="col">Review</th>
                <th scope="col">Version</th>
                <th scope="col">Nutrition</th>
              </tr>
            </thead>
            <tbody>
              {result.data.map((r) => (
                <tr key={r.id}>
                  <th scope="row">
                    <Link href={`/admin/catalog/${seg(r.id)}`}>
                      {r.emoji ? `${r.emoji} ` : ''}
                      {r.title}
                    </Link>
                    <div className="hint mono">{r.slug}</div>
                  </th>
                  <td>{r.status}</td>
                  <td>
                    <span
                      className={`badge ${r.review_state === 'reviewed' ? 'badge--on' : 'badge--warn'}`}>
                      {r.review_label}
                    </span>
                  </td>
                  <td>v{r.version_number}</td>
                  <td>
                    {r.nutrition ? (
                      <NutritionStatusBadge status={r.nutrition.status} />
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
