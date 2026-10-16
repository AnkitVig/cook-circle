import type { Metadata } from 'next';
import Link from 'next/link';

import { ProblemAlert } from '@/components/Alerts';
import { OtpSignInForm } from '@/components/OtpSignInForm';
import { PublicShell } from '@/components/SiteChrome';
import { SubmitButton } from '@/components/SubmitButton';
import { apiRequest } from '@/lib/api';
import { createSupabase, verifiedSession } from '@/lib/supabase/server';

import {
  accountOtpAction,
  accountSignOutAction,
  cancelDeletionAction,
  requestDeletionAction,
} from './actions';
import { CancelDeletionForm, RequestDeletionForm } from './DeletionControls';

export const metadata: Metadata = {
  title: 'Delete your account',
  description: 'Request deletion of your CookCircle account and data.',
  robots: { index: true, follow: true },
};

type PrivacyRequest = {
  kind: 'export' | 'delete_account';
  status: string;
  due_at: string;
};

function formatDate(iso: string): string {
  return new Intl.DateTimeFormat('en-CA', {
    dateStyle: 'full',
    timeStyle: 'short',
    timeZone: 'America/Toronto',
    timeZoneName: 'short',
  }).format(new Date(iso));
}

export default async function DeleteAccountPage({ searchParams }: PageProps<'/account/delete'>) {
  const reauth = (await searchParams).reauth === '1';
  const supabase = await createSupabase('account');
  const session = supabase ? await verifiedSession(supabase) : null;

  return (
    <PublicShell>
      <div className="prose stack">
        <h1>Delete your CookCircle account</h1>
        <p className="lead">
          You can also do this in the app under Settings → Account → Delete account.
        </p>
        <section aria-labelledby="what-happens">
          <h2 id="what-happens">What happens</h2>
          <ul>
            <li>
              Your account is scheduled for deletion after a 7-day grace period. You can cancel any
              time before then.
            </li>
            <li>
              After that we delete your private data: food log, nutrition targets, diet preferences,
              saved and hidden recipes, suggestion history and devices, and remove your sign-in.
            </li>
            <li>
              If you share a household, it passes to the next member and its pantry stays with them.
              A household with only you in it is deleted along with its pantry.
            </li>
            <li>
              We keep a minimal record of your consent choices and security audit events, as
              described in the <Link href="/legal/privacy#rights">privacy policy</Link>.
            </li>
            <li>Want a copy first? Request an export in the app before deleting.</li>
          </ul>
        </section>

        {!supabase ? (
          <p className="alert alert--info" role="status">
            Online deletion isn&apos;t available on this server yet. Delete your account in the app,
            or email us using the contact on the{' '}
            <Link href="/legal/privacy#contact">privacy policy</Link>.
          </p>
        ) : !session ? (
          <section aria-labelledby="sign-in-title" className="stack">
            <h2 id="sign-in-title">Sign in to continue</h2>
            {reauth ? (
              <p className="alert alert--info" role="status">
                For your security, deleting an account needs a fresh sign-in. Enter your email to
                get a new code.
              </p>
            ) : null}
            <p>
              To confirm it&apos;s you, we&apos;ll email a 6-digit code to the address on your
              account. If you signed in with Apple or Google, use the email that account shares with
              CookCircle, or delete your account in the app.
            </p>
            <OtpSignInForm action={accountOtpAction} />
          </section>
        ) : (
          <SignedIn accessToken={session.accessToken} email={session.email} />
        )}
      </div>
    </PublicShell>
  );
}

async function SignedIn({ accessToken, email }: { accessToken: string; email?: string }) {
  const result = await apiRequest<PrivacyRequest[]>('/v1/me/privacy-requests', {
    token: accessToken,
  });
  const pending = result.ok
    ? result.data.find((r) => r.kind === 'delete_account' && r.status === 'pending')
    : undefined;

  return (
    <section aria-labelledby="your-account" className="stack">
      <h2 id="your-account">Your account</h2>
      <div className="actions">
        <span>
          Signed in{email ? ' as ' : ''}
          {email ? <strong>{email}</strong> : null}
        </span>
        <form action={accountSignOutAction}>
          <SubmitButton variant="link">Sign out</SubmitButton>
        </form>
      </div>

      {!result.ok ? (
        <ProblemAlert problem={result.problem} context="We couldn't load your account" publicView />
      ) : pending ? (
        <div className="card stack">
          <p className="alert alert--info" role="status">
            Your account is scheduled for deletion on <strong>{formatDate(pending.due_at)}</strong>.
          </p>
          <p>Changed your mind? Cancel before that date and nothing is deleted.</p>
          <CancelDeletionForm action={cancelDeletionAction} />
        </div>
      ) : (
        <RequestDeletionForm action={requestDeletionAction} />
      )}
    </section>
  );
}
