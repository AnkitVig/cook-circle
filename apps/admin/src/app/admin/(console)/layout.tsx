import type { Metadata } from 'next';

import { AdminHeader } from '@/components/AdminHeader';
import { ProblemAlert } from '@/components/Alerts';
import { hasRole, loadStaffRoles, requireStaffSession } from '@/lib/staff';

export const metadata: Metadata = {
  title: { default: 'Staff console', template: '%s · CookCircle staff' },
  robots: { index: false, follow: false },
};

/**
 * Shapes navigation and shows a no-role message. NOT an authorization boundary: App Router
 * pages render alongside their layout, so every console page must get its data from a
 * role-enforced API call (staffApi) or check getStaffRoles() itself.
 */
export default async function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const session = await requireStaffSession();
  const result = await loadStaffRoles();
  const roles = result.ok ? result.roles : [];

  const items = [
    { href: '/admin', label: 'Dashboard' },
    ...(hasRole(roles, 'editor') ? [{ href: '/admin/catalog', label: 'Catalog' }] : []),
    ...(hasRole(roles, 'nutrition_reviewer')
      ? [{ href: '/admin/mappings', label: 'Mapping review' }]
      : []),
    // trust_safety or admin, matching app.is_staff('trust_safety'); the API enforces it.
    ...(hasRole(roles, 'trust_safety') ? [{ href: '/admin/moderation', label: 'Moderation' }] : []),
    ...(roles.includes('admin') ? [{ href: '/admin/switches', label: 'Kill switches' }] : []),
    ...(roles.includes('admin') ? [{ href: '/admin/staff', label: 'Staff roles' }] : []),
  ];

  return (
    <>
      <AdminHeader signedIn email={session.email} items={items} />
      <main id="main" tabIndex={-1}>
        {!result.ok ? (
          <ProblemAlert problem={result.problem} context="Couldn't check your staff access" />
        ) : roles.length === 0 ? (
          <div className="alert alert--error narrow" role="alert">
            <p className="alert__title">No staff role</p>
            <p>
              You&apos;re signed in and verified, but this account has no staff role. Ask a
              CookCircle admin to grant you one.
            </p>
          </div>
        ) : (
          children
        )}
      </main>
    </>
  );
}
