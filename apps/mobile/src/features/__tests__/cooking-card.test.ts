import { describe, expect, it } from '@jest/globals';

import {
  addDish,
  canShare,
  cardBody,
  hoursLeft,
  MAX_DISHES,
  photoBody,
  removeDish,
  suggestionsFromPlan,
} from '../cooking-card';

const item = (title: string, planned_on: string, meal_slot = 'dinner', status = 'planned') => ({
  title,
  planned_on,
  meal_slot,
  status,
  recipe_id: `r-${title}`,
});

describe('cooking cards', () => {
  const plan = [
    item('Dal tadka', '2026-12-21'),
    item('Poha', '2026-12-21', 'breakfast'),
    item('Pasta', '2026-12-22'),
    item('Old soup', '2026-12-20'),
    item('Skipped stew', '2026-12-21', 'dinner', 'skipped'),
    item('dal tadka', '2026-12-23'),
  ];

  it('suggests tonight from lunch/dinner today and the week from today on, without duplicates', () => {
    expect(suggestionsFromPlan(plan, 'tonight', '2026-12-21').map((d) => d.label)).toEqual([
      'Dal tadka',
    ]);
    expect(suggestionsFromPlan(plan, 'week', '2026-12-21').map((d) => d.label)).toEqual([
      'Poha',
      'Dal tadka',
      'Pasta',
    ]);
  });

  it('adds trimmed, unique dishes up to the limit and removes by position', () => {
    let dishes = addDish([], '  Jeera rice ');
    dishes = addDish(dishes, 'jeera RICE');
    dishes = addDish(dishes, '   ');
    expect(dishes).toEqual([{ label: 'Jeera rice', recipeId: null }]);
    let many = dishes;
    for (let i = 0; i < 20; i++) many = addDish(many, `Dish ${i}`);
    expect(many).toHaveLength(MAX_DISHES);
    expect(removeDish(many, 0)[0].label).toBe('Dish 0');
  });

  it('needs at least one dish to share', () => {
    expect(canShare([])).toBe(false);
    expect(canShare([{ label: 'x', recipeId: null }])).toBe(true);
  });

  it('builds a body with only the confirmed choices (T53, T55)', () => {
    const body = cardBody('tonight', [{ label: 'Dal', recipeId: 'r1' }], '  ', false, {
      visibility: 'circle',
      circleId: 'c1',
    });
    expect(body).toEqual({
      cook_event_id: null,
      kind: 'cooking_tonight',
      caption: null,
      dishes: [{ label: 'Dal', recipe_id: 'r1' }],
      keep_on_profile: false,
      visibility: 'circle',
      circle_id: 'c1',
    });
    expect(Object.keys(body)).not.toContain('kcal');
    expect(photoBody('m1', 'Made it', { visibility: 'followers' })).toMatchObject({
      kind: 'photo',
      media_ids: ['m1'],
      circle_id: null,
    });
  });

  it('reports hours left before a card leaves feeds', () => {
    const now = new Date('2026-12-21T10:00:00Z');
    expect(hoursLeft('2026-12-21T20:30:00Z', now)).toBe(11);
    expect(hoursLeft('2026-12-21T09:00:00Z', now)).toBe(0);
    expect(hoursLeft(null, now)).toBeNull();
  });
});
