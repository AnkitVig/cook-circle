import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { ProblemAlert } from '@/components/Alerts';
import { RoleRequired } from '@/components/RoleRequired';
import { seg } from '@/lib/api';
import { actionLabel, reasonLabel, slaText, when } from '@/lib/moderation';
import { getStaffRoles, hasRole, isUuid, staffApi } from '@/lib/staff';
import type { ModerationAuditEntry, ModerationCaseDetail } from '@/lib/types';

import { moderationActionAction } from '../actions';
import { PriorityBadge, StatusBadge } from '../badges';
import { CaseActions } from '../CaseActions';
import { Evidence, RestrictedEvidence, UrgentEscalation } from '../Evidence';

export const metadata: Metadata = { title: 'Moderation case' };

function shortId(id: string | null | undefined) {
  return id ? id.slice(0, 8) : 'system';
}

/**
 * One case (E14-T04). Content comes only from the snapshot stored when the case opened
 * (`evidence`); the API's live `target_preview` is never rendered. Restricted (child-safety)
 * cases arrive from the API without any evidence and show only the escalation path (D-220).
 */
export default async function ModerationCasePage({ params }: PageProps<'/admin/moderation/[id]'>) {
  if (!hasRole(await getStaffRoles(), 'trust_safety')) {
    return <RoleRequired role="trust_safety" what="review reports and moderation cases" />;
  }
  const { id } = await params;
  if (!isUuid(id)) notFound();

  const [result, audit] = await Promise.all([
    staffApi<ModerationCaseDetail>(`/v1/admin/moderation/cases/${seg(id)}`),
    staffApi<ModerationAuditEntry[]>(`/v1/admin/moderation/cases/${seg(id)}/audit`),
  ]);
  if (!result.ok) {
    if (result.problem.status === 404) notFound();
    return (
      <div className="stack">
        <p>
          <Link href="/admin/moderation">← Moderation queue</Link>
        </p>
        <ProblemAlert problem={result.problem} context="Couldn't load this case" />
      </div>
    );
  }
  const c = result.data;
  // eslint-disable-next-line react-hooks/purity -- server component: one timestamp per request
  const now = Date.now();

  return (
    <div className="stack">
      <p>
        <Link href="/admin/moderation">← Moderation queue</Link>
      </p>
      <div className="switch-row__head">
        <h1>
          {reasonLabel(c.reason)} · {c.target_type}
        </h1>
        <PriorityBadge priority={c.priority} />
        <StatusBadge status={c.status} />
        {c.restricted ? <span className="badge badge--danger">Restricted evidence</span> : null}
      </div>

      <dl className="card case-facts">
        <div>
          <dt className="label">Case</dt>
          <dd className="mono">{c.id}</dd>
        </div>
        <div>
          <dt className="label">Content</dt>
          <dd>
            {c.target_type} <span className="mono hint">{c.target_id}</span>
            {c.target_hidden ? ' · currently held from public view' : ''}
          </dd>
        </div>
        <div>
          <dt className="label">Owner</dt>
          <dd className="mono">{c.target_owner_id ?? 'none'}</dd>
        </div>
        <div>
          <dt className="label">Signal</dt>
          <dd>
            {c.source.replaceAll('_', ' ')} · {c.report_count} report
            {c.report_count === 1 ? '' : 's'}
          </dd>
        </div>
        <div>
          <dt className="label">Opened</dt>
          <dd>{when(c.opened_at)}</dd>
        </div>
        <div>
          <dt className="label">Deadline</dt>
          <dd>
            {when(c.sla_due_at)}
            {c.status === 'open' ? ` (${slaText(c.sla_due_at, now)})` : ''}
            {c.overdue ? (
              <>
                {' '}
                <span className="badge badge--danger">Overdue</span>
              </>
            ) : null}
          </dd>
        </div>
        <div>
          <dt className="label">First response</dt>
          <dd>{when(c.first_response_at)}</dd>
        </div>
        <div>
          <dt className="label">Closed</dt>
          <dd>{when(c.closed_at)}</dd>
        </div>
      </dl>

      {c.restricted ? (
        <RestrictedEvidence />
      ) : (
        <>
          {c.priority === 'urgent' ? <UrgentEscalation reason={c.reason} /> : null}
          <Evidence evidence={c.evidence} />
        </>
      )}

      <section aria-labelledby="reports-title" className="stack">
        <h2 id="reports-title">Reports</h2>
        {c.reports.length === 0 ? (
          <p className="muted">
            No member reports: this case was opened by {c.source.replaceAll('_', ' ')}.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <caption className="visually-hidden">Reports on this content</caption>
              <thead>
                <tr>
                  <th scope="col">Received</th>
                  <th scope="col">Reason</th>
                  <th scope="col">Reporter’s details</th>
                </tr>
              </thead>
              <tbody>
                {c.reports.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">{when(r.created_at)}</th>
                    <td>{reasonLabel(r.reason)}</td>
                    <td className="snapshot">
                      {c.restricted ? (
                        <span className="muted">Withheld (restricted case)</span>
                      ) : (
                        (r.details ?? <span className="muted">None given</span>)
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="hint">
          Reporter accounts are not shown here or to the owner. In a one-to-one chat the reporter
          can be inferred from the chat context, so treat it as confidential.
        </p>
      </section>

      <section aria-labelledby="history-title" className="stack">
        <h2 id="history-title">Decisions</h2>
        {c.actions.length === 0 ? (
          <p className="muted">No decisions yet.</p>
        ) : (
          <ol className="stack">
            {c.actions.map((a, i) => (
              <li key={`${a.created_at}-${i}`} className="card">
                <p>
                  <strong>{actionLabel(a.action)}</strong> · {when(a.created_at)} · staff{' '}
                  <span className="mono">{shortId(a.actor_id)}</span>
                </p>
                {a.note ? <p className="snapshot">{a.note}</p> : null}
              </li>
            ))}
          </ol>
        )}
      </section>

      <CaseActions
        caseId={c.id}
        targetType={c.target_type}
        hasOwner={c.target_owner_id !== null}
        restricted={c.restricted}
        action={moderationActionAction}
      />

      <section aria-labelledby="audit-title" className="stack">
        <h2 id="audit-title">Audit trail</h2>
        {!audit.ok ? (
          <ProblemAlert problem={audit.problem} context="Couldn't load the audit trail" />
        ) : audit.data.length === 0 ? (
          <p className="muted">No audit entries.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <caption className="visually-hidden">
                Audit entries for this case, newest first
              </caption>
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Event</th>
                  <th scope="col">Staff</th>
                  <th scope="col">Role</th>
                </tr>
              </thead>
              <tbody>
                {audit.data.map((e, i) => (
                  <tr key={`${e.created_at}-${i}`}>
                    <th scope="row">{when(e.created_at)}</th>
                    <td className="mono">{e.action}</td>
                    <td className="mono">{shortId(e.actor_id)}</td>
                    <td>{e.role}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
