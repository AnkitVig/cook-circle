'use client';

import { startTransition, useActionState, useCallback, useState } from 'react';

import { FormMessages } from '@/components/Alerts';
import { Typeahead, type TypeaheadOption } from '@/components/Typeahead';
import { useIdempotencyKey } from '@/components/useIdempotencyKey';
import type { ActionResult } from '@/lib/form-state';
import { CUISINES, MEAL_TYPES, UNITS, type RightsOut } from '@/lib/types';

import type { IngredientHit } from './actions';

export type EditorLine = {
  key: string;
  ingredient_id: string;
  name: string;
  amount: string;
  unit: string;
  food_state: string;
  optional: boolean;
  preparation_note: string;
};

export type EditorInitial = {
  title?: string;
  summary?: string;
  emoji?: string;
  cuisine?: string;
  meal_types?: string[];
  categories?: string[];
  equipment?: string[];
  steps?: string[];
  yield_servings?: number;
  time_minutes?: number;
  spice?: number;
  nutrition_assumptions?: string[];
  rights_id?: string | null;
  lines?: Omit<EditorLine, 'key'>[];
};

type Props = {
  mode: 'create' | 'version';
  recipeId?: string;
  initial: EditorInitial;
  action: (prev: ActionResult, fd: FormData) => Promise<ActionResult>;
  searchIngredients: (q: string) => Promise<IngredientHit[]>;
  rights: RightsOut[];
};

let lineCounter = 0;
const newKey = () => `line-${++lineCounter}`;

type Option = TypeaheadOption & { hit: IngredientHit };

export function VersionEditor({
  mode,
  recipeId,
  initial,
  action,
  searchIngredients,
  rights,
}: Props) {
  const [state, formAction, pending] = useActionState(action, {});
  const key = useIdempotencyKey(state.ok ? state : null);
  const [lines, setLines] = useState<EditorLine[]>(() =>
    (initial.lines ?? []).map((l) => ({ ...l, key: newKey() })),
  );

  const search = useCallback(
    async (q: string): Promise<Option[]> =>
      (await searchIngredients(q)).map((hit) => ({
        id: hit.id,
        label: hit.name,
        hint: [
          hit.matched_alias ? `matched “${hit.matched_alias}”` : null,
          hit.review_status !== 'reviewed' ? hit.review_status : null,
        ]
          .filter(Boolean)
          .join(' · '),
        hit,
      })),
    [searchIngredients],
  );

  const update = (k: string, patch: Partial<EditorLine>) =>
    setLines((ls) => ls.map((l) => (l.key === k ? { ...l, ...patch } : l)));
  const move = (index: number, delta: number) =>
    setLines((ls) => {
      const next = [...ls];
      const target = index + delta;
      if (target < 0 || target >= next.length) return ls;
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });

  const payload = JSON.stringify(
    lines.map(({ ingredient_id, amount, unit, food_state, optional, preparation_note }) => ({
      ingredient_id,
      amount,
      unit,
      food_state,
      optional,
      preparation_note,
    })),
  );

  return (
    <form
      className="stack"
      onSubmit={(e) => {
        // Submit without React's automatic form reset, so a validation error keeps the edits.
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        startTransition(() => formAction(fd));
      }}>
      <input type="hidden" name="idempotency_key" value={key} />
      {recipeId ? <input type="hidden" name="recipe_id" value={recipeId} /> : null}
      <input type="hidden" name="ingredients" value={payload} />

      <fieldset className="card stack">
        <legend>Basics</legend>
        {mode === 'create' ? (
          <div className="field">
            <label htmlFor="v-slug">Slug (URL name, can&apos;t change later)</label>
            <input
              id="v-slug"
              name="slug"
              type="text"
              required
              pattern="[a-z0-9_\-]{2,80}"
              className="mono"
              aria-describedby="v-slug-hint"
            />
            <span id="v-slug-hint" className="hint">
              Lowercase letters, digits, hyphens or underscores, e.g. <code>dal_tadka</code>.
            </span>
          </div>
        ) : null}
        <div className="grid">
          <div className="field">
            <label htmlFor="v-title">Title</label>
            <input
              id="v-title"
              name="title"
              type="text"
              required
              maxLength={120}
              defaultValue={initial.title}
            />
          </div>
          <div className="field">
            <label htmlFor="v-emoji">Emoji</label>
            <input
              id="v-emoji"
              name="emoji"
              type="text"
              maxLength={16}
              defaultValue={initial.emoji}
            />
          </div>
          <div className="field">
            <label htmlFor="v-cuisine">Cuisine</label>
            <select id="v-cuisine" name="cuisine" required defaultValue={initial.cuisine ?? ''}>
              <option value="" disabled>
                Choose
              </option>
              {CUISINES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="field">
          <label htmlFor="v-summary">Summary (optional)</label>
          <textarea id="v-summary" name="summary" maxLength={500} defaultValue={initial.summary} />
        </div>
        <fieldset>
          <legend className="label">Meal types</legend>
          <div className="actions">
            {MEAL_TYPES.map((m) => (
              <label key={m} className="checkbox">
                <input
                  type="checkbox"
                  name="meal_types"
                  value={m}
                  defaultChecked={initial.meal_types?.includes(m)}
                />
                {m}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="grid">
          <div className="field">
            <label htmlFor="v-categories">Categories (comma-separated)</label>
            <input
              id="v-categories"
              name="categories"
              type="text"
              defaultValue={initial.categories?.join(', ')}
            />
          </div>
          <div className="field">
            <label htmlFor="v-equipment">Equipment (comma-separated)</label>
            <input
              id="v-equipment"
              name="equipment"
              type="text"
              defaultValue={initial.equipment?.join(', ')}
            />
          </div>
        </div>
        <div className="grid">
          <div className="field">
            <label htmlFor="v-yield">Yield (servings)</label>
            <input
              id="v-yield"
              name="yield_servings"
              type="number"
              min={1}
              max={100}
              required
              defaultValue={initial.yield_servings ?? 2}
            />
          </div>
          <div className="field">
            <label htmlFor="v-time">Time (minutes)</label>
            <input
              id="v-time"
              name="time_minutes"
              type="number"
              min={1}
              max={1440}
              required
              defaultValue={initial.time_minutes ?? 30}
            />
          </div>
          <div className="field">
            <label htmlFor="v-spice">Spice</label>
            <select id="v-spice" name="spice" defaultValue={String(initial.spice ?? 0)}>
              <option value="0">0 · mild</option>
              <option value="1">1 · medium</option>
              <option value="2">2 · hot</option>
            </select>
          </div>
        </div>
      </fieldset>

      <fieldset className="card stack">
        <legend>Ingredients</legend>
        <Typeahead<Option>
          label="Add an ingredient"
          placeholder="Search by name or alias, e.g. jeera"
          search={search}
          onPick={(o) =>
            setLines((ls) => [
              ...ls,
              {
                key: newKey(),
                ingredient_id: o.hit.id,
                name: o.hit.name,
                amount: '',
                unit: o.hit.default_unit,
                food_state: 'raw',
                optional: false,
                preparation_note: '',
              },
            ])
          }
        />
        {lines.length === 0 ? (
          <p className="muted">No ingredients yet. Search above to add one.</p>
        ) : (
          <ol className="stack lines">
            {lines.map((l, i) => (
              <li key={l.key} className="line">
                <p className="label">
                  {i + 1}. {l.name}
                </p>
                <div className="grid grid--tight">
                  <div className="field">
                    <label htmlFor={`${l.key}-amount`}>Amount</label>
                    <input
                      id={`${l.key}-amount`}
                      type="text"
                      inputMode="decimal"
                      value={l.amount}
                      onChange={(e) => update(l.key, { amount: e.target.value })}
                      aria-describedby={`${l.key}-amount-hint`}
                    />
                    <span id={`${l.key}-amount-hint`} className="hint">
                      Empty = unknown amount (nutrition becomes partial).
                    </span>
                  </div>
                  <div className="field">
                    <label htmlFor={`${l.key}-unit`}>Unit</label>
                    <select
                      id={`${l.key}-unit`}
                      value={l.unit}
                      onChange={(e) => update(l.key, { unit: e.target.value })}>
                      {UNITS.map((u) => (
                        <option key={u} value={u}>
                          {u}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label htmlFor={`${l.key}-state`}>Food state</label>
                    <input
                      id={`${l.key}-state`}
                      type="text"
                      value={l.food_state}
                      onChange={(e) => update(l.key, { food_state: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${l.key}-note`}>Preparation note</label>
                    <input
                      id={`${l.key}-note`}
                      type="text"
                      maxLength={200}
                      value={l.preparation_note}
                      onChange={(e) => update(l.key, { preparation_note: e.target.value })}
                    />
                  </div>
                </div>
                <div className="actions">
                  <label className="checkbox">
                    <input
                      type="checkbox"
                      checked={l.optional}
                      onChange={(e) => update(l.key, { optional: e.target.checked })}
                    />
                    Optional
                  </label>
                  <button
                    type="button"
                    className="button button--secondary"
                    onClick={() => move(i, -1)}
                    disabled={i === 0}
                    aria-label={`Move ${l.name} up`}>
                    ↑
                  </button>
                  <button
                    type="button"
                    className="button button--secondary"
                    onClick={() => move(i, 1)}
                    disabled={i === lines.length - 1}
                    aria-label={`Move ${l.name} down`}>
                    ↓
                  </button>
                  <button
                    type="button"
                    className="button button--link"
                    onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}
                    aria-label={`Remove ${l.name}`}>
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ol>
        )}
      </fieldset>

      <fieldset className="card stack">
        <legend>Method and nutrition</legend>
        <div className="field">
          <label htmlFor="v-steps">Steps (one per line)</label>
          <textarea
            id="v-steps"
            name="steps"
            required
            rows={8}
            defaultValue={initial.steps?.join('\n')}
          />
        </div>
        <div className="field">
          <label htmlFor="v-assumptions">Nutrition assumptions (one per line, optional)</label>
          <textarea
            id="v-assumptions"
            name="nutrition_assumptions"
            rows={3}
            defaultValue={initial.nutrition_assumptions?.join('\n')}
          />
        </div>
        <div className="field">
          <label htmlFor="v-rights">Content rights</label>
          <select
            id="v-rights"
            name="rights_id"
            defaultValue={initial.rights_id ?? ''}
            aria-describedby="v-rights-hint">
            <option value="">None yet (publishing will be blocked)</option>
            {rights.map((r) => (
              <option key={r.id} value={r.id}>
                {rightsLabel(r)}
              </option>
            ))}
          </select>
          <span id="v-rights-hint" className="hint">
            Publishing needs a record that allows display (constitution X). Add one with “New
            content rights record” below if it isn’t listed.
          </span>
        </div>
      </fieldset>

      <FormMessages error={state.error} message={state.message} />
      <div className="actions">
        <button type="submit" className="button" disabled={pending || !key}>
          {pending
            ? 'Saving…'
            : mode === 'create'
              ? 'Create draft recipe'
              : 'Save as new draft version'}
        </button>
        <span className="hint">
          Saving never changes a published version; it creates a new draft to review.
        </span>
      </div>
    </form>
  );
}

/** "Owner · licence · display ✓ store ✗ … · expires 2027-01-01". */
export function rightsLabel(r: RightsOut): string {
  const flag = (on: boolean, name: string) => `${name} ${on ? '✓' : '✗'}`;
  return [
    r.owner,
    r.license_type,
    [
      flag(r.display_allowed, 'display'),
      flag(r.store_allowed, 'store'),
      flag(r.offline_allowed, 'offline'),
      flag(r.training_allowed, 'training'),
    ].join(' '),
    r.expires_at ? `expires ${r.expires_at.slice(0, 10)}` : null,
  ]
    .filter(Boolean)
    .join(' · ');
}
