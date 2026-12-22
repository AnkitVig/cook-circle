'use client';

import { useActionState, useId, useState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import type { ActionResult } from '@/lib/form-state';

type Props = {
  switchKey: string;
  enabled: boolean;
  action: (prev: ActionResult, formData: FormData) => Promise<ActionResult>;
};

/**
 * Toggle with a mandatory reason. Turning a switch OFF takes an explicit second confirmation,
 * since it disables a feature for every user.
 */
export function SwitchControl({ switchKey, enabled, action }: Props) {
  const [state, formAction] = useActionState(action, {});
  const [confirming, setConfirming] = useState(false);
  const id = useId();
  const target = !enabled;
  const reasonId = `${id}-reason`;

  return (
    <form
      action={(fd) => {
        setConfirming(false);
        formAction(fd);
      }}
      className="stack">
      <input type="hidden" name="key" value={switchKey} />
      <input type="hidden" name="enabled" value={String(target)} />
      <FormMessages error={state.error} message={state.message} />
      <div className="field">
        <label htmlFor={reasonId}>Reason for turning {target ? 'on' : 'off'} (required)</label>
        <textarea
          id={reasonId}
          name="reason"
          required
          minLength={3}
          maxLength={300}
          aria-describedby={`${reasonId}-hint`}
        />
        <span id={`${reasonId}-hint`} className="hint">
          Recorded in the audit log with your account.
        </span>
      </div>
      {target ? (
        <SubmitButton pendingLabel="Saving…">Turn on</SubmitButton>
      ) : confirming ? (
        <div className="alert alert--error" role="alertdialog" aria-labelledby={`${id}-confirm`}>
          <p id={`${id}-confirm`} className="alert__title">
            Turn off <span className="mono">{switchKey}</span> for everyone?
          </p>
          <p>The feature stops working for all users within about 30 seconds.</p>
          <div className="actions">
            <SubmitButton variant="danger" pendingLabel="Turning off…">
              Yes, turn it off
            </SubmitButton>
            <button
              type="button"
              className="button button--secondary"
              onClick={() => setConfirming(false)}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          className="button button--danger"
          onClick={(e) => {
            const form = e.currentTarget.form;
            if (form && !form.reportValidity()) return;
            setConfirming(true);
          }}>
          Turn off…
        </button>
      )}
    </form>
  );
}
