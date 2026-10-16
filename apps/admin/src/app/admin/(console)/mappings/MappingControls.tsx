'use client';

import { useActionState, useCallback, useId, useState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import { Typeahead, type TypeaheadOption } from '@/components/Typeahead';
import { useIdempotencyKey } from '@/components/useIdempotencyKey';
import type { ActionResult } from '@/lib/form-state';

import type { FoodHit } from './actions';

type Action = (prev: ActionResult, fd: FormData) => Promise<ActionResult>;

export function DecisionForm({ mappingId, action }: { mappingId: string; action: Action }) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  const id = useId();
  return (
    <form action={formAction} className="stack" aria-label="Review decision">
      <input type="hidden" name="idempotency_key" value={key} />
      <input type="hidden" name="mapping_id" value={mappingId} />
      <div className="field">
        <label htmlFor={`${id}-note`}>Note (required to reject)</label>
        <input id={`${id}-note`} name="note" type="text" maxLength={500} />
      </div>
      <FormMessages error={state.error} message={state.message} />
      <div className="actions">
        <SubmitButton name="decision" value="approve" pendingLabel="Saving…">
          Approve
        </SubmitButton>
        <SubmitButton name="decision" value="reject" variant="secondary" pendingLabel="Saving…">
          Reject
        </SubmitButton>
      </div>
    </form>
  );
}

type FoodOption = TypeaheadOption & { hit: FoodHit };

export function RepointForm({
  mappingId,
  action,
  searchFoods,
}: {
  mappingId: string;
  action: Action;
  searchFoods: (q: string) => Promise<FoodHit[]>;
}) {
  const [state, formAction] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  const [food, setFood] = useState<FoodHit | null>(null);
  const [pasted, setPasted] = useState('');
  const id = useId();
  const search = useCallback(
    async (q: string): Promise<FoodOption[]> =>
      (await searchFoods(q)).map((hit) => ({
        id: hit.id,
        label: hit.description,
        hint: [
          hit.source,
          hit.kcalPer100g !== null ? `${hit.kcalPer100g} kcal/100 g` : 'energy unknown',
          hit.reviewedMappings ? `${hit.reviewedMappings} reviewed mapping(s)` : 'unmapped',
        ].join(' · '),
        hit,
      })),
    [searchFoods],
  );

  return (
    <details>
      <summary>Re-point to another food…</summary>
      <form action={formAction} className="stack">
        <input type="hidden" name="idempotency_key" value={key} />
        <input type="hidden" name="mapping_id" value={mappingId} />
        <input type="hidden" name="food_source_id" value={food?.id ?? pasted} />
        <p className="alert alert--info">
          Re-pointing creates a new reviewed mapping that supersedes this one. Nutrition snapshots
          already computed or published <strong>never change</strong>; only new calculations use the
          new food.
        </p>
        <Typeahead<FoodOption>
          label="Search foods"
          placeholder="At least 2 letters"
          minChars={2}
          search={search}
          onPick={(o) => {
            setFood(o.hit);
            setPasted('');
          }}
        />
        <p aria-live="polite">
          {food ? (
            <>
              Selected: <strong>{food.description}</strong>{' '}
              <span className="hint">{food.source}</span>
            </>
          ) : (
            <span className="hint">
              Searches every imported food (mapped or not). If you already know the food ID, paste
              it below instead.
            </span>
          )}
        </p>
        <div className="field">
          <label htmlFor={`${id}-food`}>…or food ID</label>
          <input
            id={`${id}-food`}
            type="text"
            className="mono"
            autoComplete="off"
            value={pasted}
            onChange={(e) => {
              setPasted(e.target.value.trim());
              setFood(null);
            }}
          />
        </div>
        <div className="field">
          <label htmlFor={`${id}-note`}>Reason (required, audited)</label>
          <input id={`${id}-note`} name="note" type="text" required minLength={3} maxLength={500} />
        </div>
        <FormMessages error={state.error} message={state.message} />
        <div>
          <SubmitButton pendingLabel="Re-pointing…">Re-point mapping</SubmitButton>
        </div>
      </form>
    </details>
  );
}
