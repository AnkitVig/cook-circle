import { describe, expect, it } from '@jest/globals';

import i18n from '@/i18n';
import { qk } from '@/lib/query-keys';

import { barcodeEntry, cleanGtin } from '../barcode-model';
import {
  containsNutrition,
  DEFAULT_REMINDER,
  inQuietHours,
  reminderContent,
  shouldSchedule,
} from '../reminders-model';
import { switchOn } from '../switches';
import { groupPlan, reservationSummary, weekDays, weekStartOf } from '../week';

const t = i18n.t.bind(i18n) as (k: string) => string;

describe('feature switches (D-180)', () => {
  it('uses server values when present', () => {
    expect(switchOn({ 'receipts.import.enabled': true }, 'receipts.import.enabled')).toBe(true);
    expect(switchOn({ 'planning.enabled': false }, 'planning.enabled')).toBe(false);
  });
  it('falls back to server defaults: optional data features fail closed', () => {
    expect(switchOn(undefined, 'receipts.import.enabled')).toBe(false);
    expect(switchOn(null, 'barcode.lookup.enabled')).toBe(false);
    expect(switchOn({}, 'planning.enabled')).toBe(true);
  });
});

describe('plan weeks run Monday to Sunday', () => {
  it('finds the Monday of any day', () => {
    expect(weekStartOf('2026-10-15')).toBe('2026-10-12'); // Thursday
    expect(weekStartOf('2026-10-12')).toBe('2026-10-12'); // Monday
    expect(weekStartOf('2026-10-18')).toBe('2026-10-12'); // Sunday
    expect(weekStartOf('2027-01-01')).toBe('2026-12-28'); // across a year end
  });
  it('lists seven days', () => {
    expect(weekDays('2026-10-12')).toEqual([
      '2026-10-12',
      '2026-10-13',
      '2026-10-14',
      '2026-10-15',
      '2026-10-16',
      '2026-10-17',
      '2026-10-18',
    ]);
  });
  it('groups items into day and meal slots', () => {
    const items = [
      { id: 'a', planned_on: '2026-10-13', meal_slot: 'dinner' },
      { id: 'b', planned_on: '2026-10-13', meal_slot: 'lunch' },
      { id: 'c', planned_on: '2026-10-20', meal_slot: 'dinner' }, // next week: ignored
    ];
    const grid = groupPlan(items, '2026-10-12');
    expect(grid).toHaveLength(7);
    const tue = grid[1];
    expect(tue.slots.find((s) => s.slot === 'dinner')?.items.map((i) => i.id)).toEqual(['a']);
    expect(tue.slots.find((s) => s.slot === 'lunch')?.items.map((i) => i.id)).toEqual(['b']);
    expect(grid.flatMap((d) => d.slots.flatMap((s) => s.items))).toHaveLength(2);
  });
  it('summarises reservation outcomes', () => {
    expect(
      reservationSummary([
        { outcome: 'reserved' },
        { outcome: 'short' },
        { outcome: 'not_in_pantry' },
        { outcome: 'check_pantry' },
        { outcome: 'reserved' },
      ]),
    ).toEqual({ reserved: 2, short: 1, missing: 1, check: 1 });
  });
});

describe('barcode → diary values', () => {
  const food = {
    product_name: 'Oat crackers',
    brand: 'Acme',
    nutrients_per_100g: { energy_kcal: '420', protein_g: '9.5', carb_g: null, fat_g: '0' },
  };
  it('scales per-100 values to the amount; unknown stays null, known zero stays 0', () => {
    const e = barcodeEntry(food, 30, 'g', 'Food');
    expect(e.kind).toBe('manual');
    expect(e.kcal).toBe('126');
    expect(e.protein_g).toBe('2.85');
    expect(e.carb_g).toBeNull();
    expect(e.fat_g).toBe('0');
    expect(e.label).toBe('Acme Oat crackers (30 g)');
  });
  it('treats missing nutrients as unknown, never 0', () => {
    const e = barcodeEntry(
      { product_name: null, brand: null, nutrients_per_100g: {} },
      100,
      'ml',
      'Food',
    );
    expect([e.kcal, e.protein_g, e.carb_g, e.fat_g]).toEqual([null, null, null, null]);
    expect(e.label).toBe('Food (100 ml)');
  });
  it('accepts only plausible GTIN lengths', () => {
    expect(cleanGtin('0 64200 11589 6')).toBe('064200115896');
    expect(cleanGtin('12345')).toBeNull();
    expect(cleanGtin('96385074')).toBe('96385074');
  });
});

describe('cook reminders (E07-T04)', () => {
  it('handles quiet hours that wrap past midnight', () => {
    expect(inQuietHours(22, 21, 7)).toBe(true);
    expect(inQuietHours(3, 21, 7)).toBe(true);
    expect(inQuietHours(17, 21, 7)).toBe(false);
    expect(inQuietHours(7, 21, 7)).toBe(false);
    expect(inQuietHours(13, 12, 14)).toBe(true);
    expect(inQuietHours(13, 9, 9)).toBe(false);
  });
  it('is opt-in and never scheduled inside quiet hours', () => {
    expect(shouldSchedule(DEFAULT_REMINDER)).toBe(false);
    expect(shouldSchedule({ ...DEFAULT_REMINDER, enabled: true })).toBe(true);
    expect(shouldSchedule({ ...DEFAULT_REMINDER, enabled: true, hour: 22 })).toBe(false);
  });
  it('lock-screen text carries no nutrition', () => {
    const c = reminderContent(t);
    expect(c.title.length).toBeGreaterThan(0);
    expect(containsNutrition(`${c.title} ${c.body}`)).toBe(false);
    expect(containsNutrition('You have 450 kcal left')).toBe(true);
    expect(containsNutrition('25 g protein')).toBe(true);
  });
});

describe('Cycle 2 query keys', () => {
  const scope = { userId: 'u1', householdId: 'h1' };
  it('keeps receipts and barcode lookups private to the user (purged on sign-out)', () => {
    expect(qk.receipts('u1').slice(0, 2)).toEqual(['account', 'u1']);
    expect(qk.barcode('u1', '0123').slice(0, 2)).toEqual(['account', 'u1']);
  });
  it('scopes plans, lists and leftovers by household', () => {
    expect(qk.mealPlan(scope, '2026-10-12')).toContain('h1');
    expect(qk.shoppingList(scope, 'l1')).not.toEqual(
      qk.shoppingList({ userId: 'u1', householdId: 'h2' }, 'l1'),
    );
    expect(qk.leftovers(scope)).toContain('h1');
  });
});
