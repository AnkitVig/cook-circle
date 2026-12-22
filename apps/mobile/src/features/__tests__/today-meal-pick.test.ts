import { expect, it } from '@jest/globals';

import { mealPick } from '../today-meal-pick';

const items = [{ id: 'one' }, { id: 'two' }, { id: 'three' }];
const id = (value: (typeof items)[number]) => value.id;

it('starts with the top ranked eligible meal and swaps without removing options', () => {
  expect(mealPick(items, id, null)).toEqual({
    current: items[0],
    next: items[1],
    others: items.slice(1),
  });
  expect(mealPick(items, id, 'two').current).toEqual(items[1]);
  expect(mealPick(items, id, 'three').next).toEqual(items[0]);
});

it('falls back after filters change and never offers an ineligible meal', () => {
  expect(mealPick(items.slice(1), id, 'one').current).toEqual(items[1]);
  expect(mealPick(items.slice(1, 2), id, 'one').next).toBeUndefined();
  expect(mealPick([], id, 'one')).toEqual({ current: undefined, next: undefined, others: [] });
});
