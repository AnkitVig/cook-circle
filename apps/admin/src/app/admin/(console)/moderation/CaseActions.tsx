'use client';

import { useActionState, useEffect, useId, useRef, useState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import { useIdempotencyKey } from '@/components/useIdempotencyKey';
import type { ActionResult } from '@/lib/form-state';
import { ACTIONS, type ModerationAction } from '@/lib/moderation';

type Props = {
  caseId: string;
  targetType: string;
  hasOwner: boolean;
  /** Child-safety case: restore and dismiss are not offered. */
  restricted: boolean;
  action: (prev: ActionResult, fd: FormData) => Promise<ActionResult>;
};

/**
 * One decision per submission: pick an action, write the (required, audited) note, then confirm
 * in a second step. The Idempotency-Key is minted on mount and renewed after a success, so a
 * double click or network retry replays instead of acting twice. Native controls only, so the
 * whole flow works from the keyboard; Escape cancels the confirmation.
 */
export function CaseActions({ caseId, targetType, hasOwner, restricted, action }: Props) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  const [choice, setChoice] = useState<ModerationAction | ''>('');
  const [confirming, setConfirming] = useState(false);
  const id = useId();
  const confirmRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const wasConfirming = useRef(false);

  // Focus follows the step: into the confirmation when it opens, back to its trigger when it
  // closes (cancel, Escape or submit), so keyboard users never lose their place.
  useEffect(() => {
    if (confirming) confirmRef.current?.focus();
    else if (wasConfirming.current) triggerRef.current?.focus();
    wasConfirming.current = confirming;
  }, [confirming]);

  const available = ACTIONS.filter(
    (a) =>
      !(a.value === 'restore' && targetType === 'message') &&
      !(a.value === 'suspend_posting' && !hasOwner) &&
      // The API refuses these on child-safety cases (409 restricted_case, D-220).
      !(restricted && (a.value === 'restore' || a.value === 'dismiss')),
  );
  const chosen = ACTIONS.find((a) => a.value === choice);

  const cancel = () => setConfirming(false);

  return (
    <form
      action={(fd) => {
        setConfirming(false);
        formAction(fd);
      }}
      className="card stack"
      aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>Decide this case</h2>
      <input type="hidden" name="idempotency_key" value={key} />
      <input type="hidden" name="case_id" value={caseId} />

      <fieldset>
        <legend>Action (required)</legend>
        {available.map((a) => (
          <div key={a.value} className="checkbox">
            <input
              id={`${id}-${a.value}`}
              type="radio"
              name="action"
              value={a.value}
              required
              checked={choice === a.value}
              onChange={() => {
                setChoice(a.value);
                setConfirming(false);
              }}
              aria-describedby={`${id}-${a.value}-effect`}
            />
            <label htmlFor={`${id}-${a.value}`}>
              <strong>{a.label}</strong>{' '}
              <span id={`${id}-${a.value}-effect`} className="hint">
                {a.effect}
              </span>
            </label>
          </div>
        ))}
      </fieldset>

      {choice === 'suspend_posting' ? (
        <div className="field">
          <label htmlFor={`${id}-days`}>Suspension length in days (1–365)</label>
          <input
            id={`${id}-days`}
            type="number"
            name="suspend_days"
            min={1}
            max={365}
            step={1}
            defaultValue={7}
            required
          />
        </div>
      ) : null}

      <div className="field">
        <label htmlFor={`${id}-note`}>Decision note (required)</label>
        <textarea
          id={`${id}-note`}
          name="note"
          required
          minLength={3}
          maxLength={1000}
          aria-describedby={`${id}-note-hint`}
        />
        <span id={`${id}-note-hint`} className="hint">
          {restricted
            ? 'Record what you did and who you escalated to. Never describe the content itself.'
            : 'Why you decided this.'}{' '}
          Stored with the case and the audit log under your account; the owner does not see it.
        </span>
      </div>

      <FormMessages error={state.error} message={state.message} />

      {confirming && chosen ? (
        <div
          ref={confirmRef}
          tabIndex={-1}
          className="alert alert--error"
          role="alertdialog"
          aria-labelledby={`${id}-confirm`}
          aria-describedby={`${id}-confirm-effect`}
          onKeyDown={(e) => {
            if (e.key === 'Escape') cancel();
          }}>
          <p id={`${id}-confirm`} className="alert__title">
            {chosen.label}: confirm this decision?
          </p>
          <p id={`${id}-confirm-effect`}>{chosen.effect}</p>
          <div className="actions">
            <SubmitButton
              variant={choice === 'dismiss' ? 'primary' : 'danger'}
              pendingLabel="Recording…">
              Yes, {chosen.label.toLowerCase()}
            </SubmitButton>
            <button type="button" className="button button--secondary" onClick={cancel}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <div>
          <button
            ref={triggerRef}
            type="button"
            className="button"
            onClick={(e) => {
              const form = e.currentTarget.form;
              if (form && !form.reportValidity()) return;
              setConfirming(true);
            }}>
            Review and confirm…
          </button>
        </div>
      )}
    </form>
  );
}
