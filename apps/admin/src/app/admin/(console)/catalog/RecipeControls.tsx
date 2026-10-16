'use client';

import { useActionState, useState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import { useIdempotencyKey } from '@/components/useIdempotencyKey';
import type { ActionResult } from '@/lib/form-state';

type Action = (prev: ActionResult, fd: FormData) => Promise<ActionResult>;

export function ReviewForm({
  action,
  recipeId,
  versionId,
}: {
  action: Action;
  recipeId: string;
  versionId: string;
}) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  return (
    <form action={formAction} className="card stack">
      <h3>Review this version</h3>
      <input type="hidden" name="idempotency_key" value={key} />
      <input type="hidden" name="recipe_id" value={recipeId} />
      <input type="hidden" name="version_id" value={versionId} />
      <div className="field">
        <label htmlFor="review-note">Note (optional, audited)</label>
        <textarea id="review-note" name="note" maxLength={500} />
      </div>
      <FormMessages error={state.error} message={state.message} />
      <div className="actions">
        <SubmitButton name="decision" value="reviewed" pendingLabel="Saving…">
          Mark reviewed
        </SubmitButton>
        <SubmitButton name="decision" value="rejected" variant="secondary" pendingLabel="Saving…">
          Reject
        </SubmitButton>
      </div>
    </form>
  );
}

export function PublishForm({
  action,
  recipeId,
  versionId,
  versionNumber,
  nutritionStatus,
  ready,
}: {
  action: Action;
  recipeId: string;
  versionId: string;
  versionNumber: number;
  nutritionStatus: string;
  /** Gate result without partial acknowledgement. */
  ready: boolean;
}) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  const partial = nutritionStatus !== 'complete';
  return (
    <form action={formAction} className="card stack">
      <h3>Publish version {versionNumber}</h3>
      <input type="hidden" name="idempotency_key" value={key} />
      <input type="hidden" name="recipe_id" value={recipeId} />
      <input type="hidden" name="version_id" value={versionId} />
      {partial ? (
        <div className="checkbox">
          <input
            id="ack-partial"
            type="checkbox"
            name="allow_partial_nutrition"
            value="yes"
            required
          />
          <label htmlFor="ack-partial">
            I acknowledge nutrition is <strong>{nutritionStatus}</strong>. Users will see which
            nutrients are missing; unknown values show as “—”, never 0.
          </label>
        </div>
      ) : null}
      {!ready && !partial ? (
        <p className="hint">
          The publish check has blockers; publishing will be refused until they’re fixed.
        </p>
      ) : null}
      <FormMessages error={state.error} message={state.message} />
      <div>
        <SubmitButton pendingLabel="Publishing…">Publish</SubmitButton>
      </div>
      <p className="hint">
        Publishing freezes this version’s nutrition snapshot. Later changes need a new version.
      </p>
    </form>
  );
}

export function WithdrawForm({ action, recipeId }: { action: Action; recipeId: string }) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  const [confirming, setConfirming] = useState(false);
  return (
    <form
      action={(fd) => {
        setConfirming(false);
        formAction(fd);
      }}
      className="card stack">
      <h3>Withdraw recipe</h3>
      <input type="hidden" name="idempotency_key" value={key} />
      <input type="hidden" name="recipe_id" value={recipeId} />
      <div className="field">
        <label htmlFor="withdraw-reason">Reason (required, audited)</label>
        <textarea id="withdraw-reason" name="reason" required minLength={3} maxLength={500} />
      </div>
      <FormMessages error={state.error} message={state.message} />
      {confirming ? (
        <div className="alert alert--error" role="alertdialog" aria-labelledby="withdraw-confirm">
          <p id="withdraw-confirm" className="alert__title">
            Withdraw this recipe for everyone?
          </p>
          <p>It leaves recommendations and its public page returns “no longer available”.</p>
          <div className="actions">
            <SubmitButton variant="danger" pendingLabel="Withdrawing…">
              Yes, withdraw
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
        <div>
          <button
            type="button"
            className="button button--danger"
            onClick={(e) => {
              const form = e.currentTarget.form;
              if (form && !form.reportValidity()) return;
              setConfirming(true);
            }}>
            Withdraw…
          </button>
        </div>
      )}
    </form>
  );
}
