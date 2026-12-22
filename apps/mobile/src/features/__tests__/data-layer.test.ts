import { describe, expect, it } from '@jest/globals';
import type { Card, LotOut } from 'api-client';

import { getIngredient } from '@/domain/catalog';
import type { PantryItem } from '@/domain/types';
import i18n from '@/i18n';
import { ApiError, isApiError, shouldRetry, unwrap } from '@/lib/api-error';
import { ActionKey, idempotencyHeaders, idempotencyKeyFor, signatureOf } from '@/lib/idempotency';
import {
  briefParts,
  DASH,
  displayNutrient,
  displayWithUnit,
  progressFraction,
  snapshotNutrient,
} from '@/lib/nutrition-format';
import { qk } from '@/lib/query-keys';

import { cardFromApi } from '../card-model';
import { dayTotal, isInvalidOptional, optionalNumber, shiftDate } from '../diary-format';
import {
  buildImportPlan,
  hasGuestData,
  matchIngredient,
  resolveMatches,
  type GuestSnapshot,
  type ServerIngredient,
} from '../guest-import';
import { kitchenItemFromLot, lineCoverage, type KitchenItem } from '../kitchen-model';
import { prefsFromApi, prefsToApi, targetsFromApi, targetsToApi } from '../profile-mapping';
import { coverageCounts, localizeParams, reasonText, rowTitle, shortList } from '../recs-format';

const t = i18n.t.bind(i18n) as (k: string, o?: Record<string, unknown>) => string;
const exists = (k: string) => i18n.exists(k);

describe('nutrition display never turns unknown into 0 (constitution III)', () => {
  it('shows a dash for null, undefined, empty and garbage', () => {
    for (const v of [null, undefined, '', 'abc', NaN]) {
      expect(displayNutrient('energy_kcal', v)).toBe(DASH);
      expect(displayWithUnit('protein_g', v)).toBe(DASH);
    }
  });
  it('shows a real known zero as 0', () => {
    expect(displayNutrient('fat_g', '0')).toBe('0');
    expect(displayNutrient('energy_kcal', 0)).toBe('0');
  });
  it('rounds like the API: kcal to 5, macros to 1 g, small values to 0.1 g', () => {
    expect(displayNutrient('energy_kcal', '512.4')).toBe('510');
    expect(displayNutrient('energy_kcal', '513')).toBe('515');
    expect(displayNutrient('protein_g', '22.6')).toBe('23');
    expect(displayNutrient('fat_g', '0.44')).toBe('0.4');
    expect(displayWithUnit('protein_g', '22.6')).toBe('23 g');
  });
  it('card brief lists only known parts', () => {
    expect(briefParts(null, 'protein')).toEqual([]);
    expect(briefParts({ kcal: null, protein_g: null }, 'protein')).toEqual([]);
    expect(briefParts({ kcal: '452', protein_g: null }, 'protein')).toEqual(['450 kcal']);
    expect(briefParts({ kcal: null, protein_g: '18.2' }, 'protein')).toEqual(['18 g protein']);
  });
  it('reads snapshots: prefers server display, null nutrient is a dash', () => {
    const snap = {
      nutrients: {
        energy_kcal: { value: '512.40', display: '510' },
        protein_g: null,
        carb_g: { value: '40.2' },
      },
    };
    expect(snapshotNutrient(snap, 'energy_kcal')).toBe('510');
    expect(snapshotNutrient(snap, 'protein_g')).toBe(DASH);
    expect(snapshotNutrient(snap, 'fat_g')).toBe(DASH);
    expect(snapshotNutrient(snap, 'carb_g')).toBe('40');
    expect(snapshotNutrient(null, 'carb_g')).toBe(DASH);
  });
  it('progress is null when unknown and capped at 1 (no "over" state)', () => {
    expect(progressFraction(null, 2000)).toBeNull();
    expect(progressFraction('500', null)).toBeNull();
    expect(progressFraction('500', 0)).toBeNull();
    expect(progressFraction('500', 2000)).toBe(0.25);
    expect(progressFraction('2600', 2000)).toBe(1);
  });
  it('day totals: null total is a dash, never 0', () => {
    const totals = {
      energy_kcal: { total: null, known_entries: 0, incomplete_entries: 2 },
      protein_g: { total: '41.3', known_entries: 2, incomplete_entries: 0 },
    };
    expect(dayTotal(totals, 'energy_kcal').total).toBe(DASH);
    expect(dayTotal(totals, 'protein_g').total).toBe('41');
    expect(dayTotal(totals, 'fat_g').total).toBe(DASH);
  });
  it('manual fields: blank stays null, invalid is flagged', () => {
    expect(optionalNumber('')).toBeNull();
    expect(optionalNumber('  ')).toBeNull();
    expect(optionalNumber('12,5')).toBe(12.5);
    expect(optionalNumber('0')).toBe(0);
    expect(isInvalidOptional('abc')).toBe(true);
    expect(isInvalidOptional('-3')).toBe(true);
    expect(isInvalidOptional('')).toBe(false);
  });
  it('shifts local dates across month ends', () => {
    expect(shiftDate('2026-03-01', -1)).toBe('2026-02-28');
    expect(shiftDate('2026-12-31', 1)).toBe('2027-01-01');
  });
});

describe('row and reason formatting (D-055)', () => {
  it('translates *_key params and exposes them without the suffix', () => {
    const params = localizeParams({ cuisine: 'indian', cuisine_key: 'cuisine.indian' }, t);
    expect(params.cuisine).toBe('Indian');
  });
  it('renders row titles from title_key and params', () => {
    expect(
      rowTitle(
        {
          title_key: 'rows.cuisineFavourite',
          params: { cuisine: 'indian', cuisine_key: 'cuisine.indian' },
        },
        t,
        exists,
      ),
    ).toBe('Indian favourites');
    expect(rowTitle({ title_key: 'rows.quick', params: { minutes: '20' } }, t, exists)).toBe(
      'Ready in 20 minutes or less',
    );
  });
  it('falls back for unknown row keys instead of showing a raw key', () => {
    expect(rowTitle({ title_key: 'rows.somethingNew', params: {} }, t, exists)).toBe(
      'More to cook',
    );
  });
  it('renders reasons and drops ones with nothing to say', () => {
    expect(
      reasonText(
        { key: 'reason.usesYourPantry', params: { ingredients: 'paneer, spinach' } },
        t,
        exists,
      ),
    ).toBe('Uses your paneer, spinach');
    expect(
      reasonText({ key: 'reason.usesYourPantry', params: { ingredients: '' } }, t, exists),
    ).toBeNull();
    expect(reasonText({ key: 'reason.unknown', params: {} }, t, exists)).toBeNull();
  });
  it('uses the server in_kitchen count, never recounting', () => {
    expect(coverageCounts({ in_kitchen: 6, total: 8 })).toEqual({ atHome: 6, total: 8 });
  });
  it('shortens lists', () => {
    expect(shortList(['Paneer', 'Spinach'])).toBe('paneer, spinach');
    expect(shortList(['a', 'b', 'c', 'd', 'e'])).toBe('a, b, c +2');
  });
  it('maps an API card: draft label, unknown nutrition omitted, saved flag kept', () => {
    const card = {
      impression_id: 'imp-1',
      recipe_id: 'r-1',
      version_id: 'v-1',
      slug: 'palak-paneer',
      title: 'Palak paneer',
      emoji: null,
      cuisine: 'indian',
      minutes: 30,
      servings: 2,
      spice: 1,
      review_state: 'draft',
      notes: [],
      saved: true,
      nutrition: { kcal: null, protein_g: null },
      reason: { key: 'reason.usesYourPantry', params: { ingredients: 'paneer' } },
      coverage: {
        have: 5,
        in_kitchen: 6,
        total: 8,
        missing: [{ id: 'x', name: 'Cream' }],
        check_amount: [{ id: 'y', name: 'Spinach' }],
        use_soon: [],
      },
    } as unknown as Card;
    const m = cardFromApi(card, t, exists);
    expect(m.atHome).toBe(6);
    expect(m.total).toBe(8);
    expect(m.confirmed).toBe(false);
    expect(m.draft).toBe(true);
    expect(m.nutrition).toEqual([]);
    expect(m.missing).toBe('cream');
    expect(m.checkAmount).toBe('spinach');
    expect(m.reason).toBe('Uses your paneer');
    expect(m.saved).toBe(true);
  });
});

describe('query keys are scoped by user and household', () => {
  it('keeps personal data under the account root for one-call purge', () => {
    const scope = { userId: 'u1', householdId: 'h1' };
    for (const key of [
      qk.me('u1'),
      qk.pantry(scope),
      qk.recommendations(scope, { mode: 'allow_missing' }),
      qk.intakeDay('u1', '2026-10-15'),
      qk.saved('u1'),
      qk.recipe('u1', 'dal', 2),
    ]) {
      expect(key.slice(0, 2)).toEqual(['account', 'u1']);
    }
  });
  it('never shares cache between users or households', () => {
    expect(qk.pantry({ userId: 'u1', householdId: 'h1' })).not.toEqual(
      qk.pantry({ userId: 'u1', householdId: 'h2' }),
    );
    expect(qk.pantry({ userId: 'u1', householdId: 'h1' })).not.toEqual(
      qk.pantry({ userId: 'u2', householdId: 'h1' }),
    );
    expect(qk.intakeDay('u1', 'd')).not.toEqual(qk.intakeDay('u2', 'd'));
  });
  it('keeps the public catalog outside account scope', () => {
    expect(qk.ingredients('jeera', null, null)[0]).toBe('catalog');
  });
});

describe('idempotent mutation helper (constitution V)', () => {
  it('gives retries of the same variables the same key', () => {
    let n = 0;
    const make = () => `k${++n}`;
    const vars = { recipe_id: 'r', servings: 2 };
    expect(idempotencyKeyFor(vars, make)).toBe('k1');
    expect(idempotencyKeyFor(vars, make)).toBe('k1');
    expect(idempotencyHeaders(vars, make)).toEqual({ 'Idempotency-Key': 'k1' });
  });
  it('gives a new user action (new variables object) a new key', () => {
    let n = 0;
    const make = () => `k${++n}`;
    expect(idempotencyKeyFor({ a: 1 }, make)).toBe('k1');
    expect(idempotencyKeyFor({ a: 1 }, make)).toBe('k2');
  });
});

describe('screen-held action keys (B1, D-158)', () => {
  const counter = () => {
    let n = 0;
    return () => `k${++n}`;
  };
  it('reuses the key when a failed attempt is retried with the same inputs', () => {
    const action = new ActionKey(counter());
    const body = { recipe_id: 'r', servings: 2, used: { a: '100' }, accept_shortfall: false };
    const first = action.for(signatureOf(body));
    // e.g. a timeout or 5xx after the server committed: the person taps again
    expect(action.for(signatureOf({ ...body }))).toBe(first);
  });
  it('treats key order as the same inputs', () => {
    expect(signatureOf({ a: 1, b: { c: 2, d: 3 } })).toBe(signatureOf({ b: { d: 3, c: 2 }, a: 1 }));
  });
  it('gives changed inputs (amounts, accept_shortfall, portions) a new key', () => {
    const action = new ActionKey(counter());
    const k1 = action.for(signatureOf({ used: { a: '100' }, accept_shortfall: false }));
    const k2 = action.for(signatureOf({ used: { a: '120' }, accept_shortfall: false }));
    const k3 = action.for(signatureOf({ used: { a: '120' }, accept_shortfall: true }));
    expect(new Set([k1, k2, k3]).size).toBe(3);
  });
  it('starts a new action after success', () => {
    const action = new ActionKey(counter());
    const sig = signatureOf({ portions: '1' });
    const k1 = action.for(sig);
    action.succeeded();
    expect(action.for(sig)).not.toBe(k1);
  });
  it('an explicit key in the variables wins over the per-object fallback', () => {
    const make = counter();
    expect(idempotencyHeaders({ id: 'c1', key: 'screen-key' }, make)).toEqual({
      'Idempotency-Key': 'screen-key',
    });
    expect(idempotencyKeyFor({ body: {}, key: 'screen-key' }, make)).toBe('screen-key');
  });
});

describe('API errors', () => {
  const res = (status: number) => ({ ok: status < 400, status }) as Response;
  it('unwraps data on success', async () => {
    await expect(unwrap(Promise.resolve({ data: { x: 1 }, response: res(200) }))).resolves.toEqual({
      x: 1,
    });
  });
  it('throws problem details with the stable code', async () => {
    const p = unwrap(
      Promise.resolve({
        error: { code: 'insufficient_stock', title: 'Not enough', plan: { lines: [] } },
        response: res(409),
      }),
    );
    await expect(p).rejects.toBeInstanceOf(ApiError);
    const err = (await p.catch((e: unknown) => e)) as ApiError;
    expect(isApiError(err, 'insufficient_stock')).toBe(true);
    expect(isApiError(err, 409)).toBe(true);
    expect(err.body.plan).toEqual({ lines: [] });
  });
  it('treats a missing response as a network error', async () => {
    const err = (await unwrap(Promise.resolve({ error: new Error('x') })).catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(err.code).toBe('network');
  });
  it('does not retry client errors such as 409 or 429', () => {
    expect(shouldRetry(0, new ApiError(409, {}))).toBe(false);
    expect(shouldRetry(0, new ApiError(429, {}))).toBe(false);
    expect(shouldRetry(0, new ApiError(503, {}))).toBe(true);
    expect(shouldRetry(2, new ApiError(503, {}))).toBe(false);
  });
});

describe('guest → account import (E02-T07)', () => {
  const server = (slug: string, name: string, aliases: string[] = []): ServerIngredient => ({
    id: `id-${slug}`,
    slug,
    name,
    aliases,
  });

  it('matches by slug, then name, then alias', () => {
    const cumin = getIngredient('cumin');
    expect(
      matchIngredient(cumin, [server('x', 'Other'), server('cumin', 'Cumin seeds')])?.slug,
    ).toBe('cumin');
    expect(
      matchIngredient({ id: 'zz', name: 'Paneer', aliases: [] }, [server('p-1', 'paneer')])?.id,
    ).toBe('id-p-1');
    expect(
      matchIngredient({ id: 'zz', name: 'Jeera', aliases: [] }, [server('c-9', 'Cumin', ['jeera'])])
        ?.id,
    ).toBe('id-c-9');
    expect(
      matchIngredient({ id: 'zz', name: 'Dragonfruit', aliases: [] }, [server('a', 'Apple')]),
    ).toBeNull();
  });

  const pantry: PantryItem[] = [
    { id: '1', ingredientId: 'onion', quantity: null, unit: 'pcs', addedAt: '' },
    { id: '2', ingredientId: 'paneer', quantity: 200, unit: 'g', addedAt: '' },
    { id: '3', ingredientId: 'cumin', quantity: 0, unit: 'tsp', addedAt: '' },
  ];
  const guest: GuestSnapshot = {
    onboarded: true,
    prefs: {
      cuisines: ['indian'],
      householdSize: 3,
      diet: 'vegetarian',
      exclusions: [],
      allergens: ['peanut'],
      spice: 2,
    },
    targets: {
      mode: 'custom',
      kcal: 2000,
      proteinG: 100,
      carbsG: 250,
      fatG: 67,
      effectiveFrom: '2026-10-01',
    },
    pantry,
  };

  it('builds a plan: unknown amounts stay null, unmatched are listed', () => {
    const matches = new Map<string, ServerIngredient | null>([
      ['onion', server('onion', 'Onion')],
      ['paneer', server('paneer', 'Paneer')],
      ['cumin', null],
    ]);
    const plan = buildImportPlan(guest, getIngredient, matches);
    expect(plan.items).toEqual([
      { ingredient_id: 'id-onion', quantity: null, unit: null },
      { ingredient_id: 'id-paneer', quantity: '200', unit: 'g' },
    ]);
    expect(plan.unmatched).toEqual([getIngredient('cumin').name]);
    expect(plan.preferences).toMatchObject({
      cuisines: ['indian'],
      diet_pattern: 'vegetarian',
      allergens: ['peanut'],
      spice_level: 2,
    });
    expect(plan.targets).toEqual({
      mode: 'custom',
      kcal: 2000,
      protein_g: 100,
      carb_g: 250,
      fat_g: 67,
    });
    expect(plan.householdSize).toBe(3);
  });

  it('never imports the same server ingredient twice', () => {
    const same = server('onion', 'Onion');
    const plan = buildImportPlan(
      { ...guest, pantry: [pantry[0], { ...pantry[0], id: '9' }] },
      getIngredient,
      new Map([['onion', same]]),
    );
    expect(plan.items).toHaveLength(1);
  });

  it('resolves matches with one search per ingredient; failures are unmatched', async () => {
    const calls: string[] = [];
    const matches = await resolveMatches(
      [getIngredient('onion'), getIngredient('paneer')],
      async (q) => {
        calls.push(q);
        if (q === 'Paneer') throw new Error('offline');
        return [server('onion', 'Onion')];
      },
    );
    expect(matches.get('onion')?.slug).toBe('onion');
    expect(matches.get('paneer')).toBeNull();
    expect(calls[0]).toBe('Onion');
  });

  it('only offers import when there is guest data', () => {
    expect(hasGuestData(guest)).toBe(true);
    expect(hasGuestData({ ...guest, onboarded: false, pantry: [] })).toBe(false);
  });
});

describe('profile mapping', () => {
  it('round-trips preferences and keeps server-only fields', () => {
    const api = prefsToApi(
      {
        cuisines: ['canadian'],
        householdSize: 2,
        diet: 'vegan',
        exclusions: ['halal'],
        allergens: ['soy'],
        spice: 0,
      },
      {
        allergens: ['sulphites'],
        disliked_ingredient_ids: ['d1'],
        share_exclusions_with_household: false,
      },
    );
    expect(api.allergens).toEqual(['soy', 'sulphites']);
    expect(api.disliked_ingredient_ids).toEqual(['d1']);
    expect(api.share_exclusions_with_household).toBe(false);
    const back = prefsFromApi(api, 4);
    expect(back).toEqual({
      cuisines: ['canadian'],
      householdSize: 4,
      diet: 'vegan',
      exclusions: ['halal'],
      allergens: ['soy'],
      spice: 0,
    });
  });
  it('sends no numbers unless targets are custom; parses decimals back', () => {
    expect(
      targetsToApi({ mode: 'more_protein', kcal: 2000, proteinG: 1, carbsG: 1, fatG: 1 }),
    ).toEqual({
      mode: 'more_protein',
    });
    expect(targetsFromApi(null).mode).toBe('none');
    expect(
      targetsFromApi({
        mode: 'custom',
        kcal: '2000.00',
        protein_g: null,
        carb_g: '250',
        fat_g: '67',
        effective_from: '2026-10-15T10:00:00Z',
        implied_kcal: null,
      }),
    ).toMatchObject({ kcal: 2000, proteinG: null, carbsG: 250, effectiveFrom: '2026-10-15' });
  });
});

describe('kitchen model', () => {
  const lot = (over: Partial<LotOut>): LotOut =>
    ({
      id: 'l1',
      version: 3,
      quantity: '200',
      unit: 'g',
      presence_state: 'present',
      use_soon_hint: false,
      ingredient: {
        id: 'i1',
        name: 'Paneer',
        slug: 'paneer',
        emoji: '🧀',
        category: 'dairy_eggs',
        is_staple: false,
      },
      ...over,
    }) as LotOut;

  it('keeps unknown amounts unknown', () => {
    const item = kitchenItemFromLot(lot({ presence_state: 'unknown_amount', quantity: null }));
    expect(item.quantity).toBeNull();
    expect(item.empty).toBe(false);
    expect(item.version).toBe(3);
  });
  it('computes line coverage like the device logic', () => {
    const items: KitchenItem[] = [kitchenItemFromLot(lot({}))];
    expect(lineCoverage('i1', 150, 'g', items)).toBe('have');
    expect(lineCoverage('i1', 300, 'g', items)).toBe('short');
    expect(lineCoverage('i2', 10, 'g', items)).toBe('missing');
    const unknown = [kitchenItemFromLot(lot({ presence_state: 'unknown_amount', quantity: null }))];
    expect(lineCoverage('i1', 100, 'g', unknown)).toBe('check_amount');
    const empty = [kitchenItemFromLot(lot({ presence_state: 'empty', quantity: '0' }))];
    expect(lineCoverage('i1', 100, 'g', empty)).toBe('missing');
  });
});
