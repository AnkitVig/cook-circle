import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { OtpSignInForm } from '@/components/OtpSignInForm';
import { createSupabase, verifiedSession } from '@/lib/supabase/server';

import { staffOtpAction } from './actions';

export const metadata: Metadata = { title: 'Sign in' };

export default async function StaffSignInPage({ searchParams }: PageProps<'/admin/sign-in'>) {
  const expired = (await searchParams).expired === '1';
  const supabase = await createSupabase('staff');
  const session = supabase ? await verifiedSession(supabase) : null;
  // `expired` means the API rejected this session; don't bounce back (that would loop).
  if (session && !expired) redirect(session.aal === 'aal2' ? '/admin' : '/admin/mfa');

  return (
    <div className="narrow stack">
      <h1>Staff sign-in</h1>
      {session && expired ? (
        <div className="alert alert--error" role="alert">
          <p className="alert__title">Your session is no longer accepted</p>
          <p>Sign out using the button at the top of the page, then sign in again.</p>
        </div>
      ) : !supabase ? (
        <div className="alert alert--info" role="status">
          <p className="alert__title">Sign-in isn&apos;t configured</p>
          <p>
            Set <code>NEXT_PUBLIC_SUPABASE_URL</code> and{' '}
            <code>NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY</code> to enable the staff console. See{' '}
            <code>apps/admin/.env.local.example</code>.
          </p>
        </div>
      ) : (
        <>
          <p>
            Enter your work email and we&apos;ll send a one-time code. You&apos;ll then confirm with
            your authenticator app; every staff session needs two-factor verification.
          </p>
          <OtpSignInForm
            action={staffOtpAction}
            emailHint="Only existing staff accounts can sign in here."
          />
        </>
      )}
      <p className="muted">
        Looking for your CookCircle account? <Link href="/account/delete">Manage deletion</Link> or
        go to the <Link href="/">home page</Link>.
      </p>
    </div>
  );
}
