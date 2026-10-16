import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { ProblemAlert } from '@/components/Alerts';
import { Notice } from '@/components/Notice';
import { NutritionPanel, NutritionStatusBadge } from '@/components/NutritionPanel';
import { RoleRequired } from '@/components/RoleRequired';
import { query, seg } from '@/lib/api';
import { blockerText } from '@/lib/catalog-text';
import { getStaffRoles, hasRole, isUuid, staffApi } from '@/lib/staff';
import type { AdminRecipeOut, PublishCheck, VersionOut } from '@/lib/types';

import { publishAction, reviewVersionAction, withdrawAction } from '../actions';
import { PublishForm, ReviewForm, WithdrawForm } from '../RecipeControls';

export const metadata: Metadata = { title: 'Recipe' };

function when(iso: string | null | undefined) {
  return iso ? `${new Date(iso).toISOString().slice(0, 16).replace('T', ' ')} UTC` : '—';
}

export default async function RecipePage({
  params,
  searchParams,
}: PageProps<'/admin/catalog/[id]'>) {
  if (!hasRole(await getStaffRoles(), 'editor')) {
    return <RoleRequired role="editor" what="edit the recipe catalog" />;
  }
  const { id } = await params;
  if (!isUuid(id)) notFound();
  const sp = await searchParams;

  const result = await staffApi<AdminRecipeOut>(`/v1/admin/recipes/${seg(id)}`);
  if (!result.ok) {
    return (
      <div className="stack">
        <p>
          <Link href="/admin/catalog">← Catalog</Link>
        </p>
        <ProblemAlert problem={result.problem} context="Couldn't load this recipe" />
      </div>
    );
  }
  const recipe = result.data;
  const wanted = typeof sp.version === 'string' ? sp.version : undefined;
  const selected: VersionOut | undefined =
    recipe.versions.find((v) => v.id === wanted) ?? recipe.versions.at(-1);
  const current = recipe.versions.find((v) => v.id === recipe.current_version_id);

  const check = selected
    ? await staffApi<PublishCheck>(
        `/v1/admin/recipe-versions/${seg(selected.id)}/publish-check${query({ allow_partial_nutrition: false })}`,
      )
    : null;

  return (
    <div className="stack">
      <p>
        <Link href="/admin/catalog">← Catalog</Link>
      </p>
      <div className="switch-row__head">
        <h1>{current?.title ?? selected?.title ?? recipe.slug}</h1>
        <span
          className={`badge ${recipe.status === 'published' ? 'badge--on' : recipe.status === 'withdrawn' ? 'badge--warn' : 'badge--off'}`}>
          {recipe.status}
        </span>
      </div>
      <Notice code={sp.notice} />
      <p className="muted">
        <span className="mono">{recipe.slug}</span> · trust tier {recipe.trust_tier} · published{' '}
        {when(recipe.published_at)}
        {recipe.withdrawn_at ? ` · withdrawn ${when(recipe.withdrawn_at)}` : ''}
        {recipe.status === 'published' ? (
          <>
            {' '}
            · <Link href={`/r/${seg(recipe.slug)}`}>Public page</Link>
          </>
        ) : null}
      </p>

      <section aria-labelledby="versions-title" className="stack">
        <div className="switch-row__head">
          <h2 id="versions-title">Versions</h2>
          <span className="nav__spacer" />
          <Link
            className="button button--secondary"
            href={`/admin/catalog/${seg(recipe.id)}/versions/new`}>
            New version
          </Link>
        </div>
        <div className="table-wrap">
          <table>
            <caption className="visually-hidden">Recipe versions</caption>
            <thead>
              <tr>
                <th scope="col">Version</th>
                <th scope="col">Title</th>
                <th scope="col">Review</th>
                <th scope="col">Published</th>
                <th scope="col">Nutrition</th>
              </tr>
            </thead>
            <tbody>
              {recipe.versions.map((v) => (
                <tr key={v.id} aria-current={v.id === selected?.id ? 'true' : undefined}>
                  <th scope="row">
                    <Link href={`/admin/catalog/${seg(recipe.id)}?version=${seg(v.id)}`}>
                      v{v.version_number}
                    </Link>
                    {v.id === recipe.current_version_id ? (
                      <span className="badge badge--on"> current</span>
                    ) : null}
                    {v.id === selected?.id ? <span className="hint"> (selected)</span> : null}
                  </th>
                  <td>{v.title}</td>
                  <td>{v.review_state}</td>
                  <td>{when(v.published_at)}</td>
                  <td>
                    {v.nutrition ? (
                      <NutritionStatusBadge status={v.nutrition.status} />
                    ) : (
                      <span className="muted">not frozen</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {selected ? (
        <section aria-labelledby="check-title" className="stack">
          <h2 id="check-title">Publish check · v{selected.version_number}</h2>
          {!check || !check.ok ? (
            <ProblemAlert
              problem={check?.ok === false ? check.problem : { title: 'Not available' }}
              context="Couldn't run the publish check"
            />
          ) : (
            <>
              <div
                className={`alert ${check.data.ready ? 'alert--success' : 'alert--info'}`}
                role="status">
                <p className="alert__title">
                  {check.data.ready ? 'Ready to publish' : 'Not ready to publish yet'}
                </p>
                {check.data.blockers.length ? (
                  <ul>
                    {check.data.blockers.map((b) => (
                      <li key={b}>{blockerText(b)}</li>
                    ))}
                  </ul>
                ) : null}
              </div>
              <dl className="card">
                <div>
                  <dt className="label">Rights</dt>
                  <dd>
                    {check.data.blockers.some((b) => b.startsWith('rights_')) ? 'Blocked' : 'OK'}
                  </dd>
                </div>
                <div>
                  <dt className="label">Review</dt>
                  <dd>
                    {check.data.blockers.some(
                      (b) =>
                        b === 'version_not_reviewed' || b.startsWith('ingredient_not_reviewed:'),
                    )
                      ? 'Blocked'
                      : 'OK'}
                  </dd>
                </div>
                <div>
                  <dt className="label">Mapping coverage</dt>
                  <dd>
                    {check.data.unmapped_ingredients.length
                      ? `Unmapped: ${check.data.unmapped_ingredients.join(', ')}`
                      : 'All required ingredients mapped'}
                  </dd>
                </div>
                <div>
                  <dt className="label">Nutrition</dt>
                  <dd>
                    <NutritionStatusBadge status={check.data.nutrition.status} />
                    {check.data.nutrition.status !== 'complete'
                      ? ' — publishing needs explicit acknowledgement'
                      : ''}
                  </dd>
                </div>
              </dl>
              <NutritionPanel
                nutrition={check.data.nutrition}
                heading="Nutrition per serving (computed now)"
              />
            </>
          )}

          <div className="grid">
            {!selected.published_at ? (
              <ReviewForm
                action={reviewVersionAction}
                recipeId={recipe.id}
                versionId={selected.id}
              />
            ) : (
              <p className="card muted">
                v{selected.version_number} is published and immutable. Create a new version to
                change it.
              </p>
            )}
            {check?.ok ? (
              <PublishForm
                action={publishAction}
                recipeId={recipe.id}
                versionId={selected.id}
                versionNumber={selected.version_number}
                nutritionStatus={check.data.nutrition.status}
                ready={check.data.ready}
              />
            ) : null}
            {recipe.status !== 'withdrawn' ? (
              <WithdrawForm action={withdrawAction} recipeId={recipe.id} />
            ) : null}
          </div>
        </section>
      ) : (
        <p className="muted">This recipe has no versions.</p>
      )}
    </div>
  );
}
