'use client';

import { useActionState, useEffect, useRef } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import { initialOtpState, type OtpState } from '@/lib/form-state';

type Props = {
  action: (prev: OtpState, formData: FormData) => Promise<OtpState>;
  emailHint?: string;
};

/** Two-step email code sign-in. No tokens ever reach this component; cookies are httpOnly. */
export function OtpSignInForm({ action, emailHint }: Props) {
  const [state, formAction] = useActionState(action, initialOtpState);
  const codeRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (state.step === 'code') codeRef.current?.focus();
    else if (state.error) emailRef.current?.focus();
  }, [state]);

  if (state.step === 'code') {
    return (
      <form action={formAction} className="card narrow" noValidate>
        <input type="hidden" name="email" value={state.email ?? ''} />
        {state.notice ? (
          <p className="alert alert--info" role="status">
            {state.notice}
          </p>
        ) : null}
        <FormMessages error={state.error} />
        <div className="field">
          <label htmlFor="otp-code">6-digit code</label>
          <input
            ref={codeRef}
            id="otp-code"
            name="code"
            type="text"
            className="code-input"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]*"
            maxLength={10}
            required
            aria-invalid={state.error ? true : undefined}
            aria-describedby="otp-code-hint"
          />
          <span id="otp-code-hint" className="hint">
            Sent to {state.email}. Codes expire after a few minutes.
          </span>
        </div>
        <div className="actions">
          <SubmitButton name="intent" value="verify" pendingLabel="Checking…">
            Verify code
          </SubmitButton>
          <SubmitButton name="intent" value="send" variant="secondary" formNoValidate>
            Send a new code
          </SubmitButton>
          <SubmitButton name="intent" value="restart" variant="link" formNoValidate>
            Use a different email
          </SubmitButton>
        </div>
      </form>
    );
  }

  return (
    <form action={formAction} className="card narrow">
      <FormMessages error={state.error} />
      <div className="field">
        <label htmlFor="otp-email">Email address</label>
        <input
          ref={emailRef}
          id="otp-email"
          name="email"
          type="email"
          autoComplete="email"
          defaultValue={state.email}
          maxLength={320}
          required
          aria-invalid={state.error ? true : undefined}
          aria-describedby={emailHint ? 'otp-email-hint' : undefined}
        />
        {emailHint ? (
          <span id="otp-email-hint" className="hint">
            {emailHint}
          </span>
        ) : null}
      </div>
      <SubmitButton name="intent" value="send" pendingLabel="Sending…">
        Email me a code
      </SubmitButton>
    </form>
  );
}
