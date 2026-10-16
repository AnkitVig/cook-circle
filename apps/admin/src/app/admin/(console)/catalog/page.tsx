import type { Metadata } from 'next';
import Link from 'next/link';

import { ProblemAlert } from '@/components/Alerts';
import { NutritionStatusBadge } from '@/components/NutritionPanel';
import { RoleRequired } from '@/components/RoleRequired';
import { query, seg } from '@/lib/api';
import { getStaffRoles, hasRole, staffApi } from '@/lib/staff';
import { RECIPE_STATUSES, type AdminRecipeSummary } from '@/lib/types';

export const metadata: Metadata = { title: 'Catalog' };

function statusBadge(status: string) {
  const cls =
    status === 'published' ? 'badge--on' : status === 'withdrawn' ? 'badge--warn' : 'badge--off';
  return <span className={`badge ${cls}`}>{status}</span>;
}

export default async function CatalogPage({ searchParams }: PageProps<'/admin/catalog'>) {
  if (!hasRole(await getStaffRoles(), 'editor')) {
    return <RoleRequired role="editor" what="edit the recipe catalog" />;
  }
  const sp = await searchParams;
  const status = (RECIPE_STATUSES as readonly string[]).includes(String(sp.status))
    ? String(sp.status)
    : '';
  const q = typeof sp.q === 'string' ? sp.q.trim().slice(0, 80) : '';
  const result = await staffApi<AdminRecipeSummary[]>(
    `/v1/admin/recipes${query({ status, q, limit: 200 })}`,
  );

  return (
    <div className="stack">
      <div className="switch-row__head">
        <h1>Catalog</h1>
        <span className="nav__spacer" />
        <Link className="button" href="/admin/catalog/new">
          New draft recipe
        </Link>
      </div>

      <form method="get" className="card actions" aria-label="Filter recipes">
        <div className="field grow">
          <label htmlFor="cat-q">Search title or slug</label>
          <input id="cat-q" name="q" type="search" defaultValue={q} maxLength={80} />
        </div>
        <div className="field">
          <label htmlFor="cat-status">Status</label>
          <select id="cat-status" name="status" defaultValue={status}>
            <option value="">All</option>
            {RECIPE_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s.replace('_', ' ')}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="button button--secondary">
          Filter
        </button>
      </form>

      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="Couldn't load recipes" />
      ) : result.data.length === 0 ? (
        <p className="muted">No recipes match.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <caption>{`Recipes (${result.data.length})`}</caption>
            <thead>
              <tr>
                <th scope="col">Recipe</th>
                <th scope="col">Status</th>
                <th scope="col">Latest version</th>
                <th scope="col">Nutrition (published)</th>
                <th scope="col">Updated</th>
              </tr>
            </thead>
            <tbody>
              {result.data.map((r) => (
                <tr key={r.id}>
                  <th scope="row">
                    <Link href={`/admin/catalog/${seg(r.id)}`}>{r.title ?? r.slug}</Link>
                    <div className="hint mono">{r.slug}</div>
                  </th>
                  <td>{statusBadge(r.status)}</td>
                  <td>
                    {r.latest_review_state ? (
                      <span
                        className={`badge ${r.latest_review_state === 'reviewed' ? 'badge--on' : 'badge--warn'}`}>
                        {r.latest_review_state}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>
                    {r.nutrition_status ? (
                      <NutritionStatusBadge status={r.nutrition_status} />
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>{r.updated_at.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
