'use client';

import { useActionState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import type { ActionResult } from '@/lib/form-state';

type Action = (prev: ActionResult, formData: FormData) => Promise<ActionResult>;

export function RequestDeletionForm({ action }: { action: Action }) {
  const [state, formAction] = useActionState(action, {});
  return (
    <form action={formAction} className="card stack">
      <FormMessages error={state.error} message={state.message} />
      <div className="checkbox">
        <input id="confirm-delete" name="confirm" type="checkbox" value="yes" required />
        <label htmlFor="confirm-delete">
          I understand that after the grace period my food log, targets, preferences and history are
          deleted and can&apos;t be recovered.
        </label>
      </div>
      <SubmitButton variant="danger" pendingLabel="Scheduling…">
        Delete my account
      </SubmitButton>
    </form>
  );
}

export function CancelDeletionForm({
  action,
}: {
  action: (prev: ActionResult) => Promise<ActionResult>;
}) {
  const [state, formAction] = useActionState(action, {});
  return (
    <form action={formAction}>
      <FormMessages error={state.error} message={state.message} />
      <SubmitButton pendingLabel="Cancelling…">Cancel deletion and keep my account</SubmitButton>
    </form>
  );
}
