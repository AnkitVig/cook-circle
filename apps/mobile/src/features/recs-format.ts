/**
 * Localizes recommendation rows and reasons (D-055). The API sends i18n keys plus params
 * (`title_key: "rows.cuisineFavourite", params: { cuisine: "indian", cuisine_key: "cuisine.indian" }`).
 * Params ending in `_key` are themselves i18n keys: they are translated and exposed under the
 * name without the suffix, so "{{cuisine}}" renders "Indian", not "indian". Pure, unit tested.
 */
export type Translate = (key: string, options?: Record<string, unknown>) => string;
export type Exists = (key: string) => boolean;

export function localizeParams(
  params: Record<string, string>,
  t: Translate,
): Record<string, string> {
  const out: Record<string, string> = { ...params };
  for (const [name, value] of Object.entries(params)) {
    if (name.endsWith('_key') && value) out[name.slice(0, -4)] = t(value);
  }
  return out;
}

export function rowTitle(
  row: { title_key: string; params: Record<string, string> },
  t: Translate,
  exists: Exists,
): string {
  if (!exists(row.title_key)) return t('rows.fallback');
  return t(row.title_key, localizeParams(row.params, t));
}

export function reasonText(
  reason: { key: string; params: Record<string, string> },
  t: Translate,
  exists: Exists,
): string | null {
  if (!exists(reason.key)) return null;
  // A reason that needs a list but got none would read "Uses your ." – drop it instead.
  if ('ingredients' in reason.params && !reason.params.ingredients) return null;
  return t(reason.key, localizeParams(reason.params, t));
}

type Coverage = {
  have: number;
  total: number;
  in_kitchen?: number;
  missing: { name: string }[];
  check_amount: { name: string }[];
};

/**
 * "6 of 8 at home". `in_kitchen` (present at home, including "check amount" items) is the
 * server's count; older servers only send `have`. The app never recounts (D-150).
 */
export function coverageCounts(c: Coverage): { atHome: number; total: number } {
  return { atHome: c.in_kitchen ?? c.have, total: c.total };
}

/** "paneer, spinach +2" style short list of names. */
export function shortList(names: string[], max = 3): string {
  const clean = names.map((n) => n.toLowerCase()).filter(Boolean);
  if (clean.length <= max) return clean.join(', ');
  return `${clean.slice(0, max).join(', ')} +${clean.length - max}`;
}

/** Recipes whose review state isn't "reviewed" carry a visible draft label. */
export function isDraft(reviewState: string | null | undefined): boolean {
  return reviewState !== 'reviewed';
}
