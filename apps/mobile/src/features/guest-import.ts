import type { AddItem, Preferences as ApiPreferences, TargetsIn } from 'api-client';

import type { Ingredient, PantryItem, Preferences, Targets } from '@/domain/types';

import { prefsToApi, targetsToApi } from './profile-mapping';

/**
 * One-time import of guest (device) data into a new account (E02-T07, D-093, D-151).
 * Prototype ingredient ids ("paneer") are mapped to server ingredients by slug, name or alias
 * via `GET /v1/ingredients?q=`. Anything without a confident match is skipped and listed.
 * Pure apart from the injected `search`, so it is unit tested.
 */

export type ServerIngredient = { id: string; slug: string; name: string; aliases: string[] };
export type LocalIngredient = Pick<Ingredient, 'id' | 'name' | 'aliases'>;

const norm = (s: string) =>
  s
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();

export const slugify = (s: string) => norm(s).replace(/ /g, '-');

/** Best confident match, or null. Order: slug = local id, slug = slugified name, name, alias. */
export function matchIngredient(
  local: LocalIngredient,
  candidates: ServerIngredient[],
): ServerIngredient | null {
  const localSlugs = new Set([local.id, slugify(local.id), slugify(local.name)]);
  const bySlug = candidates.find((c) => localSlugs.has(c.slug));
  if (bySlug) return bySlug;
  const name = norm(local.name);
  const byName = candidates.find((c) => norm(c.name) === name);
  if (byName) return byName;
  const localNames = new Set([name, ...local.aliases.map(norm)]);
  return (
    candidates.find(
      (c) => localNames.has(norm(c.name)) || c.aliases.some((a) => localNames.has(norm(a))),
    ) ?? null
  );
}

export type GuestSnapshot = {
  onboarded: boolean;
  prefs: Preferences;
  targets: Targets;
  pantry: PantryItem[];
};

export function hasGuestData(g: GuestSnapshot): boolean {
  return g.onboarded || g.pantry.length > 0;
}

export type ImportPlan = {
  preferences: ApiPreferences;
  householdSize: number;
  targets: TargetsIn;
  items: AddItem[];
  matched: { localId: string; serverId: string; name: string }[];
  unmatched: string[];
};

/** Resolves every pantry ingredient; one search per ingredient, failures count as unmatched. */
export async function resolveMatches(
  locals: LocalIngredient[],
  search: (q: string) => Promise<ServerIngredient[]>,
): Promise<Map<string, ServerIngredient | null>> {
  const out = new Map<string, ServerIngredient | null>();
  for (const local of locals) {
    let found: ServerIngredient | null = null;
    for (const q of [local.name, ...local.aliases.slice(0, 1)]) {
      try {
        found = matchIngredient(local, await search(q));
      } catch {
        found = null;
      }
      if (found) break;
    }
    out.set(local.id, found);
  }
  return out;
}

export function buildImportPlan(
  guest: GuestSnapshot,
  lookup: (localId: string) => LocalIngredient,
  matches: Map<string, ServerIngredient | null>,
  existingPrefs?: ApiPreferences | null,
): ImportPlan {
  const items: AddItem[] = [];
  const matched: ImportPlan['matched'] = [];
  const unmatched: string[] = [];
  const seen = new Set<string>();
  for (const p of guest.pantry) {
    const local = lookup(p.ingredientId);
    const server = matches.get(p.ingredientId) ?? null;
    if (!server) {
      unmatched.push(local.name);
      continue;
    }
    if (seen.has(server.id)) continue;
    seen.add(server.id);
    matched.push({ localId: p.ingredientId, serverId: server.id, name: server.name });
    // Unknown amounts stay unknown (FR-03): quantity null is sent as null, never 0.
    items.push({
      ingredient_id: server.id,
      quantity: p.quantity === null ? null : String(p.quantity),
      unit: p.quantity === null ? null : p.unit,
    });
  }
  return {
    preferences: prefsToApi(guest.prefs, existingPrefs),
    householdSize: guest.prefs.householdSize,
    targets: targetsToApi(guest.targets),
    items,
    matched,
    unmatched,
  };
}
