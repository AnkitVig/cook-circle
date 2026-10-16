import Link from 'next/link';

import { SubmitButton } from '@/components/SubmitButton';
import { staffSignOutAction } from '@/app/admin/actions';

type NavItem = { href: string; label: string };

export function AdminHeader({
  items = [],
  email,
  signedIn,
}: {
  items?: NavItem[];
  email?: string;
  signedIn: boolean;
}) {
  return (
    <header className="site-header admin-bar">
      <div className="site-header__inner">
        <Link href="/admin" className="brand">
          <span className="brand__mark" aria-hidden="true" />
          CookCircle staff
        </Link>
        {items.length > 0 ? (
          <nav aria-label="Admin">
            <ul className="nav">
              {items.map((item) => (
                <li key={item.href}>
                  <Link href={item.href}>{item.label}</Link>
                </li>
              ))}
            </ul>
          </nav>
        ) : null}
        <span className="nav__spacer" />
        {signedIn ? (
          <div className="actions">
            {email ? <span className="muted">{email}</span> : null}
            <form action={staffSignOutAction}>
              <SubmitButton variant="secondary" pendingLabel="Signing out…">
                Sign out
              </SubmitButton>
            </form>
          </div>
        ) : null}
      </div>
    </header>
  );
}
