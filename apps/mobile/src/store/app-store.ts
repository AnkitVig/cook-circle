import Storage from 'expo-sqlite/kv-store';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import { getIngredient } from '@/domain/catalog';
import { applyDeductions, reverseDeductions } from '@/domain/kitchen';
import type { RecommendMode } from '@/domain/recommend';
import type { CookEvent, Deduction, PantryItem, Preferences, Targets, Unit } from '@/domain/types';

/**
 * Device-only state until sign-in and household scopes exist (FR-01/FR-02).
 * Nothing here is sent to a server, analytics or logs.
 */

export const DEFAULT_PREFS: Preferences = {
  cuisines: [],
  householdSize: 2,
  diet: 'none',
  exclusions: [],
  allergens: [],
  spice: 1,
};

const today = () => new Date().toISOString().slice(0, 10);

export const DEFAULT_TARGETS: Targets = {
  mode: 'none',
  kcal: null,
  proteinG: null,
  carbsG: null,
  fatG: null,
  effectiveFrom: today(),
};

export function newId(): string {
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
}

type State = {
  onboarded: boolean;
  prefs: Preferences;
  targets: Targets;
  /** Earlier target versions; changing targets never rewrites the past (FR-04). */
  targetHistory: Targets[];
  pantry: PantryItem[];
  cooks: CookEvent[];
  recMode: RecommendMode;
  skipped: { date: string; recipeIds: string[] };
};

type Actions = {
  setPrefs: (patch: Partial<Preferences>) => void;
  setTargets: (targets: Omit<Targets, 'effectiveFrom'>) => void;
  completeOnboarding: () => void;
  addIngredients: (ingredientIds: string[]) => void;
  updatePantryItem: (id: string, patch: { quantity: number | null; unit: Unit }) => void;
  removePantryItem: (id: string) => void;
  confirmCook: (recipeId: string, servingsMade: number, deductions: Deduction[]) => string;
  undoCook: (cookId: string) => void;
  skipRecipe: (recipeId: string) => void;
  clearSkipped: () => void;
  setRecMode: (mode: RecommendMode) => void;
  resetAll: () => void;
};

const initialState = (): State => ({
  onboarded: false,
  prefs: DEFAULT_PREFS,
  targets: { ...DEFAULT_TARGETS, effectiveFrom: today() },
  targetHistory: [],
  pantry: [],
  cooks: [],
  recMode: 'allow_missing',
  skipped: { date: today(), recipeIds: [] },
});

export const useAppStore = create<State & Actions>()(
  persist(
    (set, get) => ({
      ...initialState(),

      setPrefs: (patch) => set((s) => ({ prefs: { ...s.prefs, ...patch } })),

      setTargets: (next) =>
        set((s) => ({
          targetHistory: [...s.targetHistory, s.targets],
          targets: { ...next, effectiveFrom: today() },
        })),

      completeOnboarding: () => set({ onboarded: true }),

      // Duplicate taps never create duplicate items; new items start with an unknown amount.
      addIngredients: (ids) =>
        set((s) => {
          const have = new Set(s.pantry.map((p) => p.ingredientId));
          const now = new Date().toISOString();
          const added = [...new Set(ids)]
            .filter((id) => !have.has(id))
            .map((id): PantryItem => ({
              id: newId(),
              ingredientId: id,
              quantity: null,
              unit: getIngredient(id).defaultUnit,
              addedAt: now,
            }));
          return { pantry: [...s.pantry, ...added] };
        }),

      updatePantryItem: (id, patch) =>
        set((s) => ({ pantry: s.pantry.map((p) => (p.id === id ? { ...p, ...patch } : p)) })),

      removePantryItem: (id) => set((s) => ({ pantry: s.pantry.filter((p) => p.id !== id) })),

      confirmCook: (recipeId, servingsMade, deductions) => {
        const event: CookEvent = {
          id: newId(),
          recipeId,
          servingsMade,
          cookedAt: new Date().toISOString(),
          deductions,
          undoneAt: null,
        };
        set((s) => ({ pantry: applyDeductions(s.pantry, deductions), cooks: [event, ...s.cooks] }));
        return event.id;
      },

      undoCook: (cookId) => {
        const event = get().cooks.find((c) => c.id === cookId);
        if (!event || event.undoneAt) return;
        const now = new Date().toISOString();
        set((s) => ({
          pantry: reverseDeductions(s.pantry, event.deductions, now, newId),
          cooks: s.cooks.map((c) => (c.id === cookId ? { ...c, undoneAt: now } : c)),
        }));
      },

      // Skipping lasts for today only and is never a permanent dislike (FR-06).
      skipRecipe: (recipeId) =>
        set((s) => {
          const ids = s.skipped.date === today() ? s.skipped.recipeIds : [];
          return { skipped: { date: today(), recipeIds: [...ids, recipeId] } };
        }),

      clearSkipped: () => set({ skipped: { date: today(), recipeIds: [] } }),

      setRecMode: (recMode) => set({ recMode }),

      resetAll: () => set(initialState()),
    }),
    {
      name: 'cookcircle-device-state',
      version: 1,
      // Synchronous SQLite storage: state is ready on the first render, no loading flash.
      storage: createJSONStorage(() => ({
        getItem: (key) => Storage.getItemSync(key),
        setItem: (key, value) => Storage.setItemSync(key, value),
        removeItem: (key) => {
          Storage.removeItemSync(key);
        },
      })),
    },
  ),
);

/** Skipped recipe ids that still apply today. */
export function activeSkipped(skipped: State['skipped']): string[] {
  return skipped.date === today() ? skipped.recipeIds : [];
}
