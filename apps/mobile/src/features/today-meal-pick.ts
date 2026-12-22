/** Preserve the user's swap while it remains eligible. Fall back to the top ranked meal. */
export function mealPick<T>(
  items: readonly T[],
  key: (item: T) => string,
  selected: string | null,
) {
  const index = selected === null ? -1 : items.findIndex((item) => key(item) === selected);
  const current = items[Math.max(index, 0)];
  const next = items.length > 1 ? items[(Math.max(index, 0) + 1) % items.length] : undefined;
  return {
    current,
    next,
    others: current ? items.filter((item) => key(item) !== key(current)) : [],
  };
}
