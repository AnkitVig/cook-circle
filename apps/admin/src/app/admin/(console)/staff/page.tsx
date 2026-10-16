import type { Metadata } from 'next';

import { ProblemAlert } from '@/components/Alerts';
import { getStaffRoles, STAFF_ROLES, staffApi } from '@/lib/staff';
import type { StaffMemberOut } from '@/lib/types';

import { grantRoleAction, revokeRoleAction } from './actions';
import { RevokeRow } from './RevokeRow';
import { RoleForm } from './RoleForm';

export const metadata: Metadata = { title: 'Staff roles' };

const ROLE_HELP: Record<(typeof STAFF_ROLES)[number], string> = {
  editor: 'Edits the recipe and ingredient catalog.',
  nutrition_reviewer: 'Reviews nutrition data and ingredient mappings.',
  support: 'Views redacted service health; helps users with their consent.',
  trust_safety: 'Handles reports and moderation (community features).',
  admin: 'Manages kill switches and staff roles.',
};

export default async function StaffPage() {
  const roles = await getStaffRoles();

  if (!roles?.includes('admin')) {
    return (
      <div className="alert alert--error narrow" role="alert">
        <p className="alert__title">Admins only</p>
        <p>Only staff with the admin role can manage staff roles.</p>
      </div>
    );
  }

  return (
    <div className="stack">
      <h1>Staff roles</h1>
      <p className="prose muted">
        Grant the least privilege needed. Every change is audited. Staff must also sign in with
        two-factor verification before any role takes effect.
      </p>
      <Holders />
      <dl className="card">
        {STAFF_ROLES.map((r) => (
          <div key={r}>
            <dt className="mono">{r}</dt>
            <dd className="muted">{ROLE_HELP[r]}</dd>
          </div>
        ))}
      </dl>
      <div className="grid">
        <RoleForm
          title="Grant a role"
          submitLabel="Grant role"
          roles={STAFF_ROLES}
          action={grantRoleAction}
        />
        <RoleForm
          title="Revoke a role"
          submitLabel="Revoke role"
          danger
          roles={STAFF_ROLES}
          action={revokeRoleAction}
        />
      </div>
    </div>
  );
}

async function Holders() {
  const result = await staffApi<StaffMemberOut[]>('/v1/admin/staff-roles');
  if (!result.ok)
    return <ProblemAlert problem={result.problem} context="Couldn't load role holders" />;
  if (result.data.length === 0) return <p className="muted">No staff roles granted.</p>;
  const name = (m: StaffMemberOut) => m.display_name || 'No display name';
  return (
    <div className="table-wrap">
      <table>
        <caption>Current role holders ({result.data.length})</caption>
        <thead>
          <tr>
            <th scope="col">Person</th>
            <th scope="col">Role</th>
            <th scope="col">Granted</th>
            <th scope="col">
              <span className="visually-hidden">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {result.data.map((m) => (
            <tr key={`${m.user_id}-${m.role}`}>
              <th scope="row">
                {name(m)}
                <div className="hint mono">{m.user_id}</div>
              </th>
              <td className="mono">{m.role}</td>
              <td>{m.granted_at.slice(0, 10)}</td>
              <td>
                <RevokeRow
                  userId={m.user_id}
                  role={m.role}
                  who={name(m)}
                  action={revokeRoleAction}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
