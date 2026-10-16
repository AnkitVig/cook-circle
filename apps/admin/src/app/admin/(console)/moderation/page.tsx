import type { Metadata } from 'next';
import Link from 'next/link';

import { ProblemAlert } from '@/components/Alerts';
import { RoleRequired } from '@/components/RoleRequired';
import { query, seg } from '@/lib/api';
import {
  CASE_PRIORITIES,
  CASE_STATUSES,
  TARGET_TYPES,
  reasonLabel,
  slaText,
  when,
} from '@/lib/moderation';
import { getStaffRoles, hasRole, staffApi } from '@/lib/staff';
import type { ModerationCase } from '@/lib/types';

import { PriorityBadge } from './badges';

export const metadata: Metadata = { title: 'Moderation queue' };

function pick<T extends string>(allowed: readonly T[], value: unknown): T | '' {
  return (allowed as readonly unknown[]).includes(value) ? (value as T) : '';
}

/**
 * The trust & safety queue (E14-T04). The API orders it urgent → high → normal, then by SLA,
 * and audits every read. Rows show case metadata only, never content.
 */
export default async function ModerationQueuePage({
  searchParams,
}: PageProps<'/admin/moderation'>) {
  if (!hasRole(await getStaffRoles(), 'trust_safety')) {
    return <RoleRequired role="trust_safety" what="review reports and moderation cases" />;
  }
  const sp = await searchParams;
  const status = pick(CASE_STATUSES, sp.status) || 'open';
  const priority = pick(CASE_PRIORITIES, sp.priority);
  const targetType = pick(TARGET_TYPES, sp.target_type);
  const result = await staffApi<ModerationCase[]>(
    `/v1/admin/moderation/cases${query({ status, priority, target_type: targetType, limit: 200 })}`,
  );
  // eslint-disable-next-line react-hooks/purity -- server component: one timestamp per request
  const now = Date.now();

  return (
    <div className="stack">
      <h1>Moderation queue</h1>
      <p className="prose muted">
        Most urgent first, then the earliest deadline. Every view and decision is audited. Humans
        decide every action; automated signals only open or prioritise cases.
      </p>

      <form method="get" className="card actions" aria-label="Filter cases">
        <div className="field">
          <label htmlFor="mod-status">Status</label>
          <select id="mod-status" name="status" defaultValue={status}>
            {CASE_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="mod-priority">Priority</label>
          <select id="mod-priority" name="priority" defaultValue={priority}>
            <option value="">All</option>
            {CASE_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="mod-target">Content type</label>
          <select id="mod-target" name="target_type" defaultValue={targetType}>
            <option value="">All</option>
            {TARGET_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="button button--secondary">
          Filter
        </button>
      </form>

      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="Couldn't load the queue" />
      ) : result.data.length === 0 ? (
        <p className="muted" role="status">
          No {status} cases match these filters.
        </p>
      ) : (
        <div className="table-wrap">
          <table>
            <caption>{`${status[0].toUpperCase()}${status.slice(1)} cases (${result.data.length}${result.data.length === 200 ? ', first 200' : ''})`}</caption>
            <thead>
              <tr>
                <th scope="col">Case</th>
                <th scope="col">Priority</th>
                <th scope="col">Content</th>
                <th scope="col">Signal</th>
                <th scope="col">Reports</th>
                <th scope="col">Opened</th>
                <th scope="col">{status === 'open' ? 'Deadline' : 'Closed'}</th>
              </tr>
            </thead>
            <tbody>
              {result.data.map((c) => (
                <tr key={c.id}>
                  <th scope="row">
                    <Link
                      href={`/admin/moderation/${seg(c.id)}`}
                      aria-label={`Open case: ${reasonLabel(c.reason)} on a ${c.target_type}, ${c.priority} priority`}>
                      {reasonLabel(c.reason)}
                    </Link>
                    {c.restricted ? (
                      <div>
                        <span className="badge badge--danger">Restricted evidence</span>
                      </div>
                    ) : null}
                  </th>
                  <td>
                    <PriorityBadge priority={c.priority} />
                  </td>
                  <td>{c.target_type}</td>
                  <td>{c.source.replaceAll('_', ' ')}</td>
                  <td>{c.report_count}</td>
                  <td>{when(c.opened_at)}</td>
                  <td>
                    {c.status === 'open' ? (
                      <>
                        {c.overdue ? <span className="badge badge--danger">Overdue</span> : null}{' '}
                        {slaText(c.sla_due_at, now)}
                        <div className="hint">{when(c.sla_due_at)}</div>
                      </>
                    ) : (
                      when(c.closed_at)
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
