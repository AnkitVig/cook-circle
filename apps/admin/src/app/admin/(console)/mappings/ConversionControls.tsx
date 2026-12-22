'use client';

import { useRouter } from 'next/navigation';
import { useActionState, useCallback } from 'react';

import { FormMessages } from '@/components/Alerts';
import { SubmitButton } from '@/components/SubmitButton';
import { Typeahead, type TypeaheadOption } from '@/components/Typeahead';
import type { ActionResult } from '@/lib/form-state';
import { UNITS } from '@/lib/types';

import type { IngredientPick } from './actions';

export function IngredientChooser({
  search,
}: {
  search: (q: string) => Promise<IngredientPick[]>;
}) {
  const router = useRouter();
  const find = useCallback(
    async (q: string): Promise<(TypeaheadOption & { slug: string })[]> =>
      (await search(q)).map((i) => ({ id: i.id, label: i.name, hint: i.slug, slug: i.slug })),
    [search],
  );
  return (
    <Typeahead
      label="Ingredient"
      placeholder="Search by name or alias"
      search={find}
      onPick={(o) =>
        router.push(`/admin/mappings/conversions?ingredient=${encodeURIComponent(o.id)}`)
      }
    />
  );
}

export function ConversionForm({
  ingredientId,
  defaultUnit,
  action,
}: {
  ingredientId: string;
  defaultUnit: string;
  action: (prev: ActionResult, fd: FormData) => Promise<ActionResult>;
}) {
  const [state, formAction] = useActionState(action, {});
  return (
    <form action={formAction} className="card stack">
      <h2>Add or update a conversion</h2>
      <input type="hidden" name="ingredient_id" value={ingredientId} />
      <div className="grid">
        <div className="field">
          <label htmlFor="conv-unit">Unit</label>
          <select id="conv-unit" name="unit" defaultValue={defaultUnit} required>
            {UNITS.map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="conv-grams">Grams per 1 unit</label>
          <input id="conv-grams" name="grams" type="text" inputMode="decimal" required />
        </div>
        <div className="field">
          <label htmlFor="conv-edible">Edible fraction</label>
          <input
            id="conv-edible"
            name="edible_fraction"
            type="text"
            inputMode="decimal"
            defaultValue="1"
            aria-describedby="conv-edible-hint"
          />
          <span id="conv-edible-hint" className="hint">
            Share that is eaten after peeling or trimming, above 0 and up to 1.
          </span>
        </div>
        <div className="field">
          <label htmlFor="conv-state">Food state</label>
          <input id="conv-state" name="food_state" type="text" defaultValue="raw" />
        </div>
      </div>
      <div className="field">
        <label htmlFor="conv-source">Source (required)</label>
        <input
          id="conv-source"
          name="source"
          type="text"
          required
          minLength={3}
          maxLength={200}
          placeholder="e.g. CNF measure 1 tbsp, or a weighed sample"
        />
      </div>
      <FormMessages error={state.error} message={state.message} />
      <div>
        <SubmitButton pendingLabel="Saving…">Save conversion</SubmitButton>
      </div>
      <p className="hint">
        Changing a conversion bumps its version. Already published snapshots keep the figures they
        were computed with.
      </p>
    </form>
  );
}
