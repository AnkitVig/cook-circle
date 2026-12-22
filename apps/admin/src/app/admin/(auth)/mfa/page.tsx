import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { createSupabase, verifiedSession } from '@/lib/supabase/server';

import { startEnrollmentAction, verifyTotpAction } from './actions';
import { MfaFlow } from './MfaForms';

export const metadata: Metadata = { title: 'Two-factor verification' };

export default async function MfaPage() {
  const supabase = await createSupabase('staff');
  if (!supabase) redirect('/admin/sign-in');
  const session = await verifiedSession(supabase);
  if (!session) redirect('/admin/sign-in');
  if (session.aal === 'aal2') redirect('/admin');

  const { data: factors } = await supabase.auth.mfa.listFactors();
  const verified = factors?.totp[0];

  return (
    <div className="narrow stack">
      <h1>Two-factor verification</h1>
      <p>
        {verified
          ? 'Enter the current code from your authenticator app to finish signing in.'
          : 'Every staff session must be verified with an authenticator app before you can use the console.'}
      </p>
      <MfaFlow
        factorId={verified?.id}
        startEnrollment={startEnrollmentAction}
        verify={verifyTotpAction}
      />
      <p className="hint">
        Lost your authenticator? Ask a CookCircle admin to reset your two-factor setup.
      </p>
    </div>
  );
}
