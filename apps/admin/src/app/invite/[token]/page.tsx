import type { Metadata } from 'next';

import { PublicShell } from '@/components/SiteChrome';
import { StoreLinks } from '@/components/StoreLinks';

export const metadata: Metadata = {
  title: 'You’re invited',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
};

/**
 * Universal / App Link landing for household invites. When the app is installed the OS opens
 * it directly and this page is never shown. The page never reads the token or puts it in
 * visible text or links. (Next's router state in the page source carries the URL segments,
 * the same value as the address bar.) Referrer-Policy is no-referrer and responses are
 * no-store; the app accepts the token from the link or the code in the email.
 */
export default function InvitePage() {
  return (
    <PublicShell>
      <section className="narrow stack" aria-labelledby="invite-title">
        <h1 id="invite-title">You&apos;ve been invited to a CookCircle household</h1>
        <p className="lead">
          Household invites open in the CookCircle app, where you can join the shared pantry.
        </p>
        <ol>
          <li>Install CookCircle on your phone, if you haven&apos;t already.</li>
          <li>Open this invite link again on that phone, and it will open straight in the app.</li>
          <li>
            Or, in the app, choose <strong>Join a household</strong> and type the invite code from
            your email.
          </li>
        </ol>
        <StoreLinks />
        <p className="muted">
          Invites expire after a while. If yours no longer works, ask the person who invited you to
          send a new one.
        </p>
      </section>
    </PublicShell>
  );
}
