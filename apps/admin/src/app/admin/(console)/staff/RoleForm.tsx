'use client';

import { useActionState, useId } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import type { ActionResult } from '@/lib/form-state';

type Props = {
  title: string;
  submitLabel: string;
  danger?: boolean;
  roles: readonly string[];
  action: (prev: ActionResult, formData: FormData) => Promise<ActionResult>;
};

export function RoleForm({ title, submitLabel, danger, roles, action }: Props) {
  const [state, formAction] = useActionState(action, {});
  const id = useId();
  return (
    <form action={formAction} className="card stack" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{title}</h2>
      <FormMessages error={state.error} message={state.message} />
      <div className="field">
        <label htmlFor={`${id}-user`}>User ID</label>
        <input
          id={`${id}-user`}
          name="user_id"
          type="text"
          className="mono"
          required
          autoComplete="off"
          spellCheck={false}
          pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
          aria-describedby={`${id}-user-hint`}
        />
        <span id={`${id}-user-hint`} className="hint">
          The account&apos;s UUID from Supabase Auth.
        </span>
      </div>
      <div className="field">
        <label htmlFor={`${id}-role`}>Role</label>
        <select id={`${id}-role`} name="role" required defaultValue="">
          <option value="" disabled>
            Choose a role
          </option>
          {roles.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
      </div>
      <div>
        <SubmitButton variant={danger ? 'danger' : 'primary'} pendingLabel="Saving…">
          {submitLabel}
        </SubmitButton>
      </div>
    </form>
  );
}
