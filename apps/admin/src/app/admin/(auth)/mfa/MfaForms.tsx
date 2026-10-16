'use client';

import { useActionState, useEffect, useRef } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';

import type { MfaState } from '@/lib/form-state';

type Props = {
  /** Present when a verified TOTP factor already exists (sign-in challenge). */
  factorId?: string;
  startEnrollment: (prev: MfaState) => Promise<MfaState>;
  verify: (prev: MfaState, formData: FormData) => Promise<MfaState>;
};

export function MfaFlow({ factorId, startEnrollment, verify }: Props) {
  const initial: MfaState = factorId ? { step: 'verify', factorId } : { step: 'start' };
  const [enrollState, enrollAction] = useActionState(startEnrollment, initial);
  const [verifyState, verifyAction] = useActionState(verify, initial);
  const codeRef = useRef<HTMLInputElement>(null);

  const state = enrollState.step === 'verify' ? enrollState : initial;
  const activeFactor = state.factorId;

  useEffect(() => {
    if (activeFactor) codeRef.current?.focus();
  }, [activeFactor, verifyState]);

  if (!activeFactor) {
    return (
      <form action={enrollAction} className="card stack narrow">
        <FormMessages error={enrollState.error} />
        <p>
          Staff accounts need an authenticator app (for example 1Password, Google Authenticator or
          Authy). Set one up now; you&apos;ll use it every time you sign in.
        </p>
        <SubmitButton pendingLabel="Preparing…">Set up authenticator</SubmitButton>
      </form>
    );
  }

  const enrolling = Boolean(state.secret);
  return (
    <div className="stack narrow">
      {enrolling ? (
        <section className="card stack" aria-labelledby="scan-title">
          <h2 id="scan-title">1. Add CookCircle to your authenticator</h2>
          {state.qrCode ? (
            // eslint-disable-next-line @next/next/no-img-element -- data: URI from Supabase, not an optimisable asset
            <img
              className="qr"
              src={state.qrCode}
              alt="QR code to add CookCircle to your authenticator app. The setup key below has the same information."
            />
          ) : null}
          <div>
            <p className="label" id="secret-label">
              Can&apos;t scan? Enter this setup key:
            </p>
            <p className="mono" aria-labelledby="secret-label">
              {state.secret}
            </p>
          </div>
        </section>
      ) : null}
      <form action={verifyAction} className="card stack">
        {enrolling ? <h2>2. Enter the code it shows</h2> : null}
        <input type="hidden" name="factorId" value={activeFactor} />
        <FormMessages error={verifyState.error} />
        <div className="field">
          <label htmlFor="totp-code">6-digit authenticator code</label>
          <input
            ref={codeRef}
            id="totp-code"
            name="code"
            type="text"
            className="code-input"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            maxLength={6}
            required
            aria-invalid={verifyState.error ? true : undefined}
          />
        </div>
        <SubmitButton pendingLabel="Verifying…">Verify</SubmitButton>
      </form>
    </div>
  );
}
