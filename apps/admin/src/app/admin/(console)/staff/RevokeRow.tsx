'use client';

import { useActionState, useState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import type { ActionResult } from '@/lib/form-state';

/** Per-row revoke with an explicit confirmation step. */
export function RevokeRow({
  userId,
  role,
  who,
  action,
}: {
  userId: string;
  role: string;
  who: string;
  action: (prev: ActionResult, fd: FormData) => Promise<ActionResult>;
}) {
  const [state, formAction] = useActionState(action, {});
  const [confirming, setConfirming] = useState(false);
  return (
    <form
      action={(fd) => {
        setConfirming(false);
        formAction(fd);
      }}>
      <input type="hidden" name="user_id" value={userId} />
      <input type="hidden" name="role" value={role} />
      <FormMessages error={state.error} />
      {confirming ? (
        <div className="actions" role="group" aria-label={`Confirm revoking ${role} from ${who}`}>
          <SubmitButton variant="danger" pendingLabel="Revoking…">
            Confirm revoke
          </SubmitButton>
          <button
            type="button"
            className="button button--secondary"
            onClick={() => setConfirming(false)}>
            Cancel
          </button>
        </div>
      ) : (
        <button
          type="button"
          className="button button--secondary"
          onClick={() => setConfirming(true)}
          aria-label={`Revoke ${role} from ${who}`}>
          Revoke
        </button>
      )}
    </form>
  );
}
