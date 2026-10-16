import type { Metadata } from 'next';

import { getStaffRoles, STAFF_ROLES } from '@/lib/staff';

import { grantRoleAction, revokeRoleAction } from './actions';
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
      <p className="hint">
        The API doesn&apos;t list current role holders yet; that view arrives with the staff
        directory endpoint.
      </p>
    </div>
  );
}
