/**
 * Query keys. Everything personal lives under ['account', userId, …] so sign-out can purge it
 * in one call, and shared kitchen data is additionally scoped by household id so switching
 * households never shows another kitchen's cache. Public catalog data is under ['catalog', …].
 */
export type Scope = { userId: string; householdId?: string | null };

const acct = (userId: string) => ['account', userId] as const;
const hh = (s: Scope) => [...acct(s.userId), 'household', s.householdId ?? 'none'] as const;

export const qk = {
  allAccount: () => ['account'] as const,
  account: acct,
  me: (userId: string) => [...acct(userId), 'me'] as const,
  household: (s: Scope) => [...hh(s), 'detail'] as const,
  invites: (s: Scope) => [...hh(s), 'invites'] as const,
  pantry: (s: Scope) => [...hh(s), 'pantry'] as const,
  cookEvents: (s: Scope) => [...hh(s), 'cook-events'] as const,
  recommendationsAll: (s: Scope) => [...hh(s), 'recommendations'] as const,
  recommendations: (s: Scope, params: Record<string, unknown>) =>
    [...hh(s), 'recommendations', params] as const,
  recipe: (userId: string, slug: string, servings: number | null) =>
    [...acct(userId), 'recipe', slug, servings] as const,
  intakeAll: (userId: string) => [...acct(userId), 'intake'] as const,
  intakeDay: (userId: string, date: string) => [...acct(userId), 'intake', date] as const,
  saved: (userId: string) => [...acct(userId), 'saved'] as const,
  privacyRequests: (userId: string) => [...acct(userId), 'privacy-requests'] as const,
  notificationPrefs: (userId: string) => [...acct(userId), 'notification-prefs'] as const,
  // Cycle 2 (planning, shopping, leftovers are household-shared; receipts and barcode
  // lookups are private to the user: barcodes reveal what someone eats).
  mealPlan: (s: Scope, weekStart: string) => [...hh(s), 'meal-plan', weekStart] as const,
  availability: (s: Scope) => [...hh(s), 'availability'] as const,
  shoppingLists: (s: Scope) => [...hh(s), 'shopping-lists'] as const,
  shoppingList: (s: Scope, id: string) => [...hh(s), 'shopping-lists', id] as const,
  leftovers: (s: Scope) => [...hh(s), 'leftovers'] as const,
  receipts: (userId: string) => [...acct(userId), 'receipts'] as const,
  receipt: (userId: string, id: string) => [...acct(userId), 'receipts', id] as const,
  barcode: (userId: string, gtin: string) => [...acct(userId), 'barcode', gtin] as const,
  config: () => ['config'] as const,
  ingredients: (q: string, cuisine: string | null, category: string | null) =>
    ['catalog', 'ingredients', q, cuisine, category] as const,
  foods: (q: string) => ['catalog', 'foods', q] as const,
  /** Catalog queries that can reveal what someone ate (food search/amounts): purged on sign-out. */
  personalCatalog: () => [['catalog', 'foods'] as const, ['catalog', 'food'] as const],
  food: (id: string, amount: string, unit: string) =>
    ['catalog', 'food', id, amount, unit] as const,
};
