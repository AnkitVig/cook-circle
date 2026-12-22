import { useMemo } from 'react';

import { CATEGORY_ORDER, INGREDIENTS, searchIngredients } from '@/domain/catalog';
import type { Preferences, Targets } from '@/domain/types';
import {
  isOwner,
  useIngredientBrowse,
  useIngredientSearch,
  useMe,
  useMode,
  usePantry,
  useUpdateHousehold,
  useUpdatePreferences,
  useUpdateTargets,
} from '@/data/hooks';
import { useDebounced } from '@/lib/use-debounced';
import { DEFAULT_PREFS, useAppStore } from '@/store/app-store';

import { kitchenItemFromGuest, kitchenItemFromLot, type KitchenItem } from './kitchen-model';
import { prefsFromApi, prefsToApi, targetsFromApi, targetsToApi } from './profile-mapping';

/**
 * Thin adapters so each screen renders the same UI in guest mode (device store + domain logic)
 * and account mode (API via TanStack Query) without duplicating components (D-152).
 */

export function useIsAccount() {
  return useMode() === 'account';
}

// ---- Preferences & targets -----------------------------------------------------------------

export function useProfileSource() {
  const account = useIsAccount();
  const guestPrefs = useAppStore((s) => s.prefs);
  const guestTargets = useAppStore((s) => s.targets);
  const setGuestPrefs = useAppStore((s) => s.setPrefs);
  const setGuestTargets = useAppStore((s) => s.setTargets);
  const me = useMe();
  const putPrefs = useUpdatePreferences();
  const putTargets = useUpdateTargets();
  const patchHousehold = useUpdateHousehold();

  const accountPrefs = useMemo(
    () =>
      me.data
        ? prefsFromApi(me.data.preferences, me.data.household.default_servings)
        : DEFAULT_PREFS,
    [me.data],
  );
  const accountTargets = useMemo(() => targetsFromApi(me.data?.targets), [me.data]);

  if (!account) {
    return {
      ready: true,
      prefs: guestPrefs,
      targets: guestTargets,
      canEditHouseholdSize: true,
      saving: false,
      savePrefs: async (patch: Partial<Preferences>) => setGuestPrefs(patch),
      saveTargets: async (next: Omit<Targets, 'effectiveFrom'>) => setGuestTargets(next),
    };
  }
  const owner = isOwner(me.data);
  return {
    ready: !!me.data,
    prefs: accountPrefs,
    targets: accountTargets,
    canEditHouseholdSize: owner,
    saving: putPrefs.isPending || putTargets.isPending || patchHousehold.isPending,
    savePrefs: async (patch: Partial<Preferences>) => {
      const merged = { ...accountPrefs, ...patch };
      await putPrefs.mutateAsync(prefsToApi(merged, me.data?.preferences));
      if (
        owner &&
        patch.householdSize !== undefined &&
        patch.householdSize !== me.data?.household.default_servings
      ) {
        await patchHousehold.mutateAsync({ defaultServings: patch.householdSize });
      }
    },
    saveTargets: async (next: Omit<Targets, 'effectiveFrom'>) => {
      await putTargets.mutateAsync(targetsToApi(next));
    },
  };
}

// ---- Kitchen ---------------------------------------------------------------------------------

export function useKitchenItems(opts: { watch?: boolean } = {}) {
  const account = useIsAccount();
  const guestPantry = useAppStore((s) => s.pantry);
  const pantry = usePantry({ watch: account && opts.watch });
  const items = useMemo<KitchenItem[]>(
    () =>
      account
        ? (pantry.data?.lots ?? []).map(kitchenItemFromLot)
        : guestPantry.map(kitchenItemFromGuest),
    [account, pantry.data, guestPantry],
  );
  return {
    items,
    account,
    loading: account && pantry.isPending,
    error: account && pantry.isError ? pantry.error : null,
    /** Cached data shown while the latest refresh failed (offline read-only). */
    stale: account && pantry.isError && !!pantry.data,
    refreshing: account && pantry.isRefetching,
    refetch: () => (account ? pantry.refetch() : undefined),
  };
}

// ---- Ingredient picker ------------------------------------------------------------------------

export type PickerItem = {
  id: string;
  name: string;
  emoji: string;
  category: string;
  matchedAlias?: string | null;
};

export type PickerSection = { category: string | null; items: PickerItem[] };

export function useIngredientOptions(query: string, cuisine: string | null) {
  const account = useIsAccount();
  const q = useDebounced(query.trim(), 250);
  const search = useIngredientSearch(q, cuisine, account && q.length > 0);
  const browse = useIngredientBrowse(CATEGORY_ORDER, cuisine, account && q.length === 0);

  return useMemo(() => {
    if (!account) {
      const pool = cuisine
        ? INGREDIENTS.filter((i) => i.cuisines.includes(cuisine as never))
        : INGREDIENTS;
      const results = searchIngredients(query, pool).map((i): PickerItem => ({
        id: i.id,
        name: i.name,
        emoji: i.emoji,
        category: i.category,
      }));
      const sections: PickerSection[] = query.trim()
        ? [{ category: null, items: results }]
        : CATEGORY_ORDER.map((category) => ({
            category,
            items: results.filter((i) => i.category === category),
          })).filter((s) => s.items.length > 0);
      return { sections, loading: false, error: false, retry: () => {} };
    }
    const toItem = (i: {
      id: string;
      name: string;
      emoji: string | null;
      category: string;
      matched_alias?: string | null;
    }): PickerItem => ({
      id: i.id,
      name: i.name,
      emoji: i.emoji ?? '🥫',
      category: i.category,
      matchedAlias: i.matched_alias,
    });
    if (q.length > 0) {
      return {
        sections: [{ category: null, items: (search.data ?? []).map(toItem) }],
        loading: search.isPending,
        error: search.isError,
        retry: () => void search.refetch(),
      };
    }
    const sections = CATEGORY_ORDER.map((category, idx) => ({
      category,
      items: (browse[idx]?.data ?? []).map(toItem),
    })).filter((s) => s.items.length > 0);
    return {
      sections,
      loading: browse.some((b) => b.isPending),
      error: browse.some((b) => b.isError),
      retry: () => browse.forEach((b) => void b.refetch()),
    };
  }, [account, cuisine, query, q, search, browse]);
}
