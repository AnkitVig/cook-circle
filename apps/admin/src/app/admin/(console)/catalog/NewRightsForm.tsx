'use client';

import { useActionState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import { useIdempotencyKey } from '@/components/useIdempotencyKey';
import type { ActionResult } from '@/lib/form-state';

const FLAGS = [
  { name: 'display_allowed', label: 'Display', hint: 'Show the recipe in the app and on the web.' },
  { name: 'store_allowed', label: 'Store', hint: 'Keep a copy in our database.' },
  { name: 'offline_allowed', label: 'Offline', hint: 'Cache it on devices for offline use.' },
  {
    name: 'training_allowed',
    label: 'Model training',
    hint: 'Use it to train models. Off by default; only tick with explicit permission.',
  },
];

/**
 * Separate from the version editor (forms can't nest). Each permission is its own checkbox,
 * all unticked: a source URL alone grants nothing.
 */
export function NewRightsForm({
  action,
}: {
  action: (prev: ActionResult, fd: FormData) => Promise<ActionResult>;
}) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  return (
    <details className="card">
      <summary>New content rights record</summary>
      <form action={formAction} className="stack">
        <input type="hidden" name="idempotency_key" value={key} />
        <div className="grid">
          <div className="field">
            <label htmlFor="cr-owner">Owner</label>
            <input id="cr-owner" name="owner" type="text" required maxLength={200} />
          </div>
          <div className="field">
            <label htmlFor="cr-license">Licence type</label>
            <input
              id="cr-license"
              name="license_type"
              type="text"
              required
              maxLength={80}
              placeholder="e.g. owned, licensed, cc-by"
            />
          </div>
          <div className="field">
            <label htmlFor="cr-expires">Expires (optional)</label>
            <input id="cr-expires" name="expires_at" type="date" />
          </div>
        </div>
        <div className="field">
          <label htmlFor="cr-url">Source URL (optional, https)</label>
          <input id="cr-url" name="source_url" type="url" pattern="https://.*" maxLength={500} />
        </div>
        <div className="field">
          <label htmlFor="cr-attr">Attribution (optional)</label>
          <input id="cr-attr" name="attribution" type="text" maxLength={300} />
        </div>
        <fieldset>
          <legend className="label">Permissions (each one is separate)</legend>
          {FLAGS.map((f) => (
            <div key={f.name} className="checkbox">
              <input id={`cr-${f.name}`} name={f.name} type="checkbox" value="yes" />
              <label htmlFor={`cr-${f.name}`}>
                <strong>{f.label}</strong> <span className="hint">{f.hint}</span>
              </label>
            </div>
          ))}
        </fieldset>
        <FormMessages error={state.error} message={state.message} />
        <div>
          <SubmitButton pendingLabel="Saving…">Create rights record</SubmitButton>
        </div>
      </form>
    </details>
  );
}
