import type { LotOut } from 'api-client';

import { getIngredient } from '@/domain/catalog';
import type { CoverageStatus } from '@/domain/kitchen';
import type { PantryItem } from '@/domain/types';

/**
 * One kitchen row, whichever mode produced it. Guest items come from the device store,
 * account items from `GET /v1/pantry` lots. Pure, unit tested.
 */
export type KitchenItem = {
  id: string;
  ingredientId: string;
  name: string;
  emoji: string;
  category: string;
  /** null = "I have this; amount unknown" and must stay unknown (FR-03, D-016). */
  quantity: number | null;
  unit: string;
  useSoon: boolean;
  empty: boolean;
  /** Optimistic-concurrency version (account mode only). */
  version: number | null;
};

const toNumber = (v: string | null): number | null => {
  if (v === null || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export function kitchenItemFromLot(lot: LotOut): KitchenItem {
  const quantity = lot.presence_state === 'unknown_amount' ? null : toNumber(lot.quantity);
  return {
    id: lot.id,
    ingredientId: lot.ingredient.id,
    name: lot.ingredient.name ?? lot.ingredient.slug ?? '',
    emoji: lot.ingredient.emoji ?? '🥫',
    category: lot.ingredient.category ?? 'pantry',
    quantity,
    unit: lot.unit,
    useSoon: lot.use_soon_hint,
    empty: lot.presence_state === 'empty' || quantity === 0,
    version: lot.version,
  };
}

export function kitchenItemFromGuest(p: PantryItem): KitchenItem {
  const ing = getIngredient(p.ingredientId);
  return {
    id: p.id,
    ingredientId: p.ingredientId,
    name: ing.name,
    emoji: ing.emoji,
    category: ing.category,
    quantity: p.quantity,
    unit: p.unit,
    useSoon: false,
    empty: p.quantity === 0,
    version: null,
  };
}

/**
 * Coverage of one recipe line against account lots, with the same semantics as the device
 * logic: presence alone isn't enough stock; an unknown amount is "check amount".
 */
export function lineCoverage(
  ingredientId: string,
  amount: number | null,
  unit: string,
  items: KitchenItem[],
): CoverageStatus {
  const mine = items.filter((i) => i.ingredientId === ingredientId && !i.empty);
  if (mine.length === 0) return 'missing';
  if (amount === null) return 'have';
  if (mine.some((i) => i.quantity === null || i.unit !== unit)) {
    const known = mine
      .filter((i) => i.quantity !== null && i.unit === unit)
      .reduce((s, i) => s + (i.quantity ?? 0), 0);
    return known >= amount ? 'have' : 'check_amount';
  }
  const total = mine.reduce((s, i) => s + (i.quantity ?? 0), 0);
  return total >= amount ? 'have' : 'short';
}
