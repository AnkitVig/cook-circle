import type { Metadata } from 'next';
import Link from 'next/link';

import { ProblemAlert } from '@/components/Alerts';
import { Notice } from '@/components/Notice';
import { RoleRequired } from '@/components/RoleRequired';
import { query } from '@/lib/api';
import { getStaffRoles, hasRole, staffApi } from '@/lib/staff';
import { MAPPING_STATUSES, type MappingOut } from '@/lib/types';

import { decideMappingAction, repointMappingAction, searchFoodsAction } from './actions';
import { DecisionForm, RepointForm } from './MappingControls';

export const metadata: Metadata = { title: 'Mapping review' };

function confidenceText(c: string) {
  const n = Number(c);
  return Number.isFinite(n) ? `${Math.round(n * 100)}%` : c;
}

export default async function MappingsPage({ searchParams }: PageProps<'/admin/mappings'>) {
  if (!hasRole(await getStaffRoles(), 'nutrition_reviewer')) {
    return <RoleRequired role="nutrition_reviewer" what="review nutrition mappings" />;
  }
  const sp = await searchParams;
  const status = (MAPPING_STATUSES as readonly string[]).includes(String(sp.status))
    ? String(sp.status)
    : 'proposed';
  const result = await staffApi<MappingOut[]>(`/v1/admin/mappings${query({ status })}`);

  return (
    <div className="stack">
      <div className="switch-row__head">
        <h1>Mapping review</h1>
        <span className="nav__spacer" />
        <Link className="button button--secondary" href="/admin/mappings/conversions">
          Unit conversions
        </Link>
      </div>
      <Notice code={sp.notice} />
      <p className="prose muted">
        Each ingredient maps to one reviewed source food that its nutrition is calculated from.
        Approving or re-pointing affects <strong>new</strong> calculations only: published nutrition
        snapshots never change (T52).
      </p>

      <nav aria-label="Mapping status">
        <ul className="nav">
          {MAPPING_STATUSES.map((s) => (
            <li key={s}>
              <Link
                href={`/admin/mappings?status=${s}`}
                aria-current={s === status ? 'page' : undefined}>
                {s}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="Couldn't load mappings" />
      ) : result.data.length === 0 ? (
        <p className="muted">No {status} mappings.</p>
      ) : (
        <ul className="stack" role="list" aria-label={`${status} mappings`}>
          {result.data.map((m) => (
            <li key={m.id} className="card stack">
              <div className="mapping-compare">
                <div>
                  <p className="label">Ingredient</p>
                  <p>{m.ingredient_name}</p>
                  <p className="hint">State: {m.food_state}</p>
                </div>
                <div aria-hidden="true" className="mapping-compare__arrow">
                  →
                </div>
                <div>
                  <p className="label">Source food</p>
                  <p>{m.food_description}</p>
                  <p className="hint">
                    {m.provider} {m.data_version}
                  </p>
                </div>
              </div>
              <p>
                Confidence <strong>{confidenceText(m.confidence)}</strong> · method {m.method} ·{' '}
                <span className="badge badge--off">{m.review_status}</span>
                {m.review_note ? <span className="muted"> · note: “{m.review_note}”</span> : null}
                {m.supersedes_id ? (
                  <span className="hint"> · supersedes an earlier mapping</span>
                ) : null}
              </p>
              {m.review_status === 'proposed' ? (
                <DecisionForm mappingId={m.id} action={decideMappingAction} />
              ) : null}
              {m.review_status === 'reviewed' ? (
                <RepointForm
                  mappingId={m.id}
                  action={repointMappingAction}
                  searchFoods={searchFoodsAction}
                />
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
