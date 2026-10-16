import { getIngredient } from '@/domain/catalog';
import type { Unit } from '@/domain/types';

/** "1.5 tsp", "500 g", "2 pcs": trims trailing zeros, max 2 decimals. */
export function formatQty(quantity: number, unit: Unit | string): string {
  const n = Number.isInteger(quantity)
    ? String(quantity)
    : String(Math.round(quantity * 100) / 100);
  return `${n}\u00a0${unit}`;
}

/** "paneer, spinach and 2 more" style list of ingredient names. */
export function nameList(ingredientIds: string[], max = 3): string {
  const names = ingredientIds.map((id) => getIngredient(id).name.toLowerCase());
  if (names.length <= max) return names.join(', ');
  return `${names.slice(0, max).join(', ')} +${names.length - max}`;
}

/** Accepts "1.5" or "1,5" (fr-CA); returns null for anything that is not a number ≥ 0. */
export function parseAmount(text: string): number | null {
  const normalized = text.trim().replace(',', '.');
  if (!/^\d+(\.\d+)?$/.test(normalized)) return null;
  return Number(normalized);
}
