import { useIsFocused } from 'expo-router';
import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
  type QueryKey,
} from '@tanstack/react-query';
import {
  acceptInvite,
  addPantryItems,
  attestAge,
  cancelAccountDeletion,
  confirmCook,
  createInvite,
  deleteIntake,
  deletePantryLot,
  getFood,
  getHousehold,
  getMe,
  getMyIntakeSummary,
  getNotificationPreferences,
  getPantry,
  getRecipe,
  getRecommendations,
  leaveHousehold,
  listCookEvents,
  listInvites,
  listMyIntake,
  listPrivacyRequests,
  listSavedRecipes,
  logIntake,
  previewCook,
  removeMember,
  requestAccountDeletion,
  requestExport,
  revokeInvite,
  searchFoods,
  searchIngredients,
  sendRecommendationFeedback,
  transferOwnership,
  undoCook,
  undoRecommendationFeedback,
  updateConsents,
  updateHousehold,
  updateIntake,
  updateNotificationPreferences,
  updatePantryLot,
  updatePreferences,
  updateProfile,
  updateTargets,
  type AddItem,
  type CatalogFoodIn,
  type ConsentState,
  type CookConfirm,
  type CookPortionIn,
  type CookRequest,
  type FeedbackIn,
  type IntakePatch,
  type LotPatch,
  type ManualIn,
  type MeOut,
  type NotificationPref,
  type PantryOut,
  type Preferences as ApiPreferences,
  type ProfilePatch,
  type RecommendationRequest,
  type TargetsIn,
} from 'api-client';
import { useEffect, useRef } from 'react';

import { newKey } from '@/lib/api';
import { unwrap } from '@/lib/api-error';
import { ActionKey, idempotencyHeaders } from '@/lib/idempotency';
import { qk, type Scope } from '@/lib/query-keys';
import { useSessionStore } from '@/store/session-store';

import { useAuth } from './providers';

/**
 * Idempotency-Key header: the explicit screen-held `key` in the variables when present
 * (shared stock and intake, D-158), otherwise stable per variables object.
 */
const idem = (vars: object) => idempotencyHeaders(vars, newKey);

export const POLL_MS = 15_000;

// ---- Mode & scope ---------------------------------------------------------------------------

export function useMode() {
  return useSessionStore((s) => s.mode);
}

/** userId when an account session is active, else null (guest / signed out). */
export function useAccountUserId(): string | null {
  const mode = useMode();
  const { userId } = useAuth();
  return mode === 'account' ? userId : null;
}

export function useMe() {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.me(userId ?? 'none'),
    queryFn: () => unwrap(getMe()),
    enabled: !!userId,
    staleTime: 60_000,
  });
}

/** User + household scope for keys; null until /me has loaded. */
export function useScope(): Scope | null {
  const userId = useAccountUserId();
  const me = useMe();
  if (!userId || !me.data) return null;
  return { userId, householdId: me.data.household.id };
}

function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: QueryKey[]) =>
    Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })));
}

/** Marks recommendations stale without refetching (each fetch creates a server session). */
function useStaleRecommendations() {
  const qc = useQueryClient();
  return (scope: Scope | null) =>
    scope && qc.invalidateQueries({ queryKey: qk.recommendationsAll(scope), refetchType: 'none' });
}

// ---- Household --------------------------------------------------------------------------------

export function useHousehold(opts: { poll?: boolean } = {}) {
  const scope = useScope();
  const focused = useIsFocused();
  return useQuery({
    queryKey: qk.household(scope ?? { userId: 'none' }),
    queryFn: () => unwrap(getHousehold()),
    enabled: !!scope,
    refetchInterval: opts.poll && focused ? POLL_MS : false,
  });
}

export function useInvites(enabled: boolean) {
  const scope = useScope();
  return useQuery({
    queryKey: qk.invites(scope ?? { userId: 'none' }),
    queryFn: () => unwrap(listInvites()),
    enabled: !!scope && enabled,
  });
}

function useHouseholdMutation<V extends object, R>(fn: (vars: V) => Promise<R>, all = false) {
  const scope = useScope();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () =>
      scope &&
      (all
        ? qc.invalidateQueries({ queryKey: qk.account(scope.userId) })
        : Promise.all([
            qc.invalidateQueries({ queryKey: qk.household(scope) }),
            qc.invalidateQueries({ queryKey: qk.invites(scope) }),
            qc.invalidateQueries({ queryKey: qk.me(scope.userId) }),
          ])),
  });
}

export const useCreateInvite = () =>
  useHouseholdMutation((v: { email: string }) =>
    unwrap(createInvite({ body: { email: v.email }, headers: idem(v) })),
  );
export const useRevokeInvite = () =>
  useHouseholdMutation((v: { id: string }) =>
    unwrap(revokeInvite({ path: { invite_id: v.id }, headers: idem(v) })),
  );
export const useRemoveMember = () =>
  useHouseholdMutation((v: { userId: string }) =>
    unwrap(removeMember({ path: { user_id: v.userId }, headers: idem(v) })),
  );
export const useTransferOwnership = () =>
  useHouseholdMutation((v: { userId: string }) =>
    unwrap(transferOwnership({ body: { user_id: v.userId }, headers: idem(v) })),
  );
export const useUpdateHousehold = () =>
  useHouseholdMutation((v: { name?: string; defaultServings?: number }) =>
    unwrap(
      updateHousehold({
        body: { name: v.name ?? null, default_servings: v.defaultServings ?? null },
        headers: idem(v),
      }),
    ),
  );
/** Leaving or joining changes the household scope: refresh everything personal. */
export const useLeaveHousehold = () =>
  useHouseholdMutation((v: object) => unwrap(leaveHousehold({ headers: idem(v) })), true);
export const useAcceptInvite = () =>
  useHouseholdMutation(
    (v: { code?: string; token?: string }) =>
      unwrap(
        acceptInvite({ body: { code: v.code ?? null, token: v.token ?? null }, headers: idem(v) }),
      ),
    true,
  );

// ---- Profile, preferences, targets, consents -----------------------------------------------------

function useMeMutation<V extends object, R>(fn: (vars: V) => Promise<R>, recs = false) {
  const userId = useAccountUserId();
  const scope = useScope();
  const invalidate = useInvalidate();
  const staleRecs = useStaleRecommendations();
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      if (!userId) return;
      if (recs) await staleRecs(scope);
      await invalidate(qk.me(userId));
    },
  });
}

export const useUpdateProfile = () =>
  useMeMutation((v: ProfilePatch) => unwrap(updateProfile({ body: v, headers: idem(v) })));
export const useUpdatePreferences = () =>
  useMeMutation(
    (v: ApiPreferences) => unwrap(updatePreferences({ body: v, headers: idem(v) })),
    true,
  );
export const useUpdateTargets = () =>
  useMeMutation((v: TargetsIn) => unwrap(updateTargets({ body: v, headers: idem(v) })), true);
export const useUpdateConsents = () =>
  useMeMutation((v: ConsentState) => unwrap(updateConsents({ body: v, headers: idem(v) })), true);
export const useAttestAge = () =>
  useMeMutation((v: { birthYear: number; installId: string }) =>
    unwrap(
      attestAge({
        body: { birth_year: v.birthYear, install_id: v.installId },
        headers: idem(v),
      }),
    ),
  );

// ---- Pantry -----------------------------------------------------------------------------------

/**
 * Household pantry. While the screen is focused, the household's `pantry_revision` is polled
 * every 15 s and the pantry refetched only when another member changed it (E04-T05).
 */
export function usePantry(opts: { watch?: boolean } = {}) {
  const scope = useScope();
  const qc = useQueryClient();
  const pantry = useQuery({
    queryKey: qk.pantry(scope ?? { userId: 'none' }),
    queryFn: () => unwrap(getPantry()),
    enabled: !!scope,
  });
  const household = useHousehold({ poll: opts.watch });
  const remote = household.data?.pantry_revision;
  const local = pantry.data?.pantry_revision;
  useEffect(() => {
    if (scope && remote !== undefined && local !== undefined && remote !== local) {
      void qc.invalidateQueries({ queryKey: qk.pantry(scope) });
    }
  }, [remote, local, scope, qc]);
  return pantry;
}

function usePantryMutation<V extends object, R>(fn: (vars: V) => Promise<R>) {
  const scope = useScope();
  const invalidate = useInvalidate();
  const staleRecs = useStaleRecommendations();
  return useMutation({
    mutationFn: fn,
    onSettled: async () => {
      if (!scope) return;
      await staleRecs(scope);
      await invalidate(qk.pantry(scope), qk.household(scope));
    },
  });
}

export const useAddPantryItems = () =>
  usePantryMutation((v: { items: AddItem[]; key?: string }) =>
    unwrap(addPantryItems({ body: { items: v.items }, headers: idem(v) })),
  );
export const useUpdateLot = () =>
  usePantryMutation((v: { id: string; patch: LotPatch; key?: string }) =>
    unwrap(updatePantryLot({ path: { lot_id: v.id }, body: v.patch, headers: idem(v) })),
  );
export const useDeleteLot = () =>
  usePantryMutation((v: { id: string; expectedVersion: number }) =>
    unwrap(
      deletePantryLot({
        path: { lot_id: v.id },
        query: { expected_version: v.expectedVersion },
        headers: idem(v),
      }),
    ),
  );

/** Replace one lot in the cache (used with the `current` lot a 409 stale_version returns). */
export function useSetLotInCache() {
  const scope = useScope();
  const qc = useQueryClient();
  return (lot: PantryOut['lots'][number]) => {
    // After sign-out the cache is purged; never write into a key that no longer exists.
    if (!scope || qc.getQueryData(qk.pantry(scope)) === undefined) return;
    qc.setQueryData<PantryOut>(qk.pantry(scope), (old) =>
      old ? { ...old, lots: old.lots.map((l) => (l.id === lot.id ? lot : l)) } : old,
    );
  };
}

// ---- Catalog ----------------------------------------------------------------------------------

const CATALOG_STALE = 60 * 60_000;

export function useIngredientSearch(q: string, cuisine: string | null, enabled = true) {
  return useQuery({
    queryKey: qk.ingredients(q, cuisine, null),
    queryFn: () =>
      unwrap(
        searchIngredients({
          query: {
            q: q || null,
            cuisine: (cuisine as 'indian' | null) ?? null,
            limit: 50,
          },
        }),
      ),
    enabled,
    staleTime: CATALOG_STALE,
    placeholderData: keepPreviousData,
  });
}

/** Browsing without a query: one request per category (the API caps a page at 50). */
export function useIngredientBrowse(categories: string[], cuisine: string | null, enabled = true) {
  return useQueries({
    queries: categories.map((category) => ({
      queryKey: qk.ingredients('', cuisine, category),
      queryFn: () =>
        unwrap(
          searchIngredients({
            query: {
              category: category as 'produce',
              cuisine: (cuisine as 'indian' | null) ?? null,
              limit: 50,
            },
          }),
        ),
      enabled,
      staleTime: CATALOG_STALE,
    })),
  });
}

export function useRecipe(slug: string | undefined, servings: number | null) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.recipe(userId ?? 'none', slug ?? '', servings),
    queryFn: () =>
      unwrap(getRecipe({ path: { id_or_slug: slug! }, query: { servings: servings ?? null } })),
    enabled: !!userId && !!slug,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });
}

export function useFoodSearch(q: string) {
  return useQuery({
    queryKey: qk.foods(q),
    queryFn: () => unwrap(searchFoods({ query: { q } })),
    enabled: q.trim().length >= 2,
    staleTime: CATALOG_STALE,
    placeholderData: keepPreviousData,
  });
}

export function useFoodAmount(id: string | null, amount: string, unit: string) {
  return useQuery({
    queryKey: qk.food(id ?? '', amount, unit),
    queryFn: () =>
      unwrap(getFood({ path: { food_id: id! }, query: { amount, unit: unit as 'g' } })),
    enabled: !!id && Number(amount) > 0,
    staleTime: CATALOG_STALE,
    retry: false,
  });
}

// ---- Recommendations -------------------------------------------------------------------------------

/** One key per recommendation request, kept across its retries, dropped after success. */
const recommendationKeys = new ActionKey(newKey);

export function useRecommendations(params: RecommendationRequest) {
  const scope = useScope();
  return useQuery({
    queryKey: qk.recommendations(scope ?? { userId: 'none' }, params as Record<string, unknown>),
    queryFn: async () => {
      const signature = JSON.stringify([scope, params]);
      const key = recommendationKeys.for(signature);
      const out = await unwrap(
        getRecommendations({ body: params, headers: { 'Idempotency-Key': key } }),
      );
      recommendationKeys.succeeded();
      return out;
    },
    enabled: !!scope,
    staleTime: 10 * 60_000,
    // A 429 (rate limited) keeps the last results on screen (placeholder + no retry on 4xx).
    placeholderData: keepPreviousData,
    refetchOnWindowFocus: false,
  });
}

export function useFeedback() {
  const userId = useAccountUserId();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: FeedbackIn) =>
      unwrap(sendRecommendationFeedback({ body: v, headers: idem(v) })),
    onSuccess: (_d, v) => {
      if (userId && (v.action === 'save' || v.action === 'unsave'))
        void invalidate(qk.saved(userId));
    },
  });
}

export function useUndoFeedback() {
  const userId = useAccountUserId();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: { id: string }) =>
      unwrap(undoRecommendationFeedback({ path: { feedback_id: v.id }, headers: idem(v) })),
    onSuccess: () => userId && invalidate(qk.saved(userId)),
  });
}

export function useSaved() {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.saved(userId ?? 'none'),
    queryFn: () => unwrap(listSavedRecipes()),
    enabled: !!userId,
  });
}

// ---- Cooking ----------------------------------------------------------------------------------

export function useCookEvents(limit = 30) {
  const scope = useScope();
  return useQuery({
    queryKey: [...qk.cookEvents(scope ?? { userId: 'none' }), limit],
    queryFn: () => unwrap(listCookEvents({ query: { limit } })),
    enabled: !!scope,
  });
}

export function usePreviewCook() {
  return useMutation({
    mutationFn: (v: CookRequest) => unwrap(previewCook({ body: v, headers: idem(v) })),
  });
}

function useCookMutation<V extends object, R>(fn: (vars: V) => Promise<R>) {
  const scope = useScope();
  const invalidate = useInvalidate();
  const staleRecs = useStaleRecommendations();
  return useMutation({
    mutationFn: fn,
    // Settled, not success: a 409 (insufficient_stock, already_undone) also means our view
    // of the shared kitchen is out of date (§15).
    onSettled: async () => {
      if (!scope) return;
      await staleRecs(scope);
      await invalidate(
        qk.pantry(scope),
        qk.household(scope),
        qk.cookEvents(scope),
        qk.intakeAll(scope.userId),
      );
    },
  });
}

export const useConfirmCook = () =>
  useCookMutation((v: { body: CookConfirm; key: string }) =>
    unwrap(confirmCook({ body: v.body, headers: idem(v) })),
  );
export const useUndoCook = () =>
  useCookMutation((v: { id: string; key: string }) =>
    unwrap(undoCook({ path: { cook_event_id: v.id }, headers: idem(v) })),
  );

// ---- Intake (private) --------------------------------------------------------------------------

export function useIntakeDay(date: string) {
  const userId = useAccountUserId();
  const key = qk.intakeDay(userId ?? 'none', date);
  const summary = useQuery({
    queryKey: [...key, 'summary'],
    queryFn: () => unwrap(getMyIntakeSummary({ query: { date } })),
    enabled: !!userId,
  });
  const entries = useQuery({
    queryKey: [...key, 'entries'],
    queryFn: () => unwrap(listMyIntake({ query: { date } })),
    enabled: !!userId,
  });
  return { summary, entries };
}

function useIntakeMutation<V extends object, R>(fn: (vars: V) => Promise<R>) {
  const scope = useScope();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    // Settled: a 409 (portion_exceeds_batch, cook_undone) means batch portions changed.
    onSettled: () => scope && invalidate(qk.intakeAll(scope.userId), qk.cookEvents(scope)),
  });
}

export const useLogIntake = () =>
  useIntakeMutation((v: { body: CookPortionIn | ManualIn | CatalogFoodIn; key: string }) =>
    unwrap(logIntake({ body: v.body, headers: idem(v) })),
  );
export const useUpdateIntake = () =>
  useIntakeMutation((v: { id: string; patch: IntakePatch; key?: string }) =>
    unwrap(updateIntake({ path: { entry_id: v.id }, body: v.patch, headers: idem(v) })),
  );
export const useDeleteIntake = () =>
  useIntakeMutation((v: { id: string }) =>
    unwrap(deleteIntake({ path: { entry_id: v.id }, headers: idem(v) })),
  );

// ---- Privacy & notifications ----------------------------------------------------------------------

export function usePrivacyRequests() {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.privacyRequests(userId ?? 'none'),
    queryFn: () => unwrap(listPrivacyRequests()),
    enabled: !!userId,
  });
}

function usePrivacyMutation<V extends object, R>(fn: (vars: V) => Promise<R>) {
  const userId = useAccountUserId();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => userId && invalidate(qk.privacyRequests(userId), qk.me(userId)),
  });
}

export const useRequestExport = () =>
  usePrivacyMutation((v: object) => unwrap(requestExport({ headers: idem(v) })));
export const useRequestDeletion = () =>
  usePrivacyMutation((v: object) => unwrap(requestAccountDeletion({ headers: idem(v) })));
export const useCancelDeletion = () =>
  usePrivacyMutation((v: object) => unwrap(cancelAccountDeletion({ headers: idem(v) })));

export function useNotificationPrefs() {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.notificationPrefs(userId ?? 'none'),
    queryFn: () => unwrap(getNotificationPreferences()),
    enabled: !!userId,
  });
}

export function useUpdateNotificationPrefs() {
  const userId = useAccountUserId();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { prefs: NotificationPref[] }) =>
      unwrap(updateNotificationPreferences({ body: v.prefs, headers: idem(v) })),
    onSuccess: (data) => {
      if (userId && qc.getQueryData(qk.notificationPrefs(userId)) !== undefined) {
        qc.setQueryData(qk.notificationPrefs(userId), data);
      }
    },
  });
}

// ---- Misc --------------------------------------------------------------------------------------

/** True when the signed-in user owns the household. */
export function isOwner(me: MeOut | undefined): boolean {
  return me?.household.my_role === 'owner';
}

/** Runs `fn` once per screen focus when the query is stale (recommendations refresh lazily). */
export function useRefetchOnFocusIfStale(q: { isStale: boolean; refetch: () => unknown }) {
  const focused = useIsFocused();
  const last = useRef(false);
  useEffect(() => {
    if (focused && !last.current && q.isStale) void q.refetch();
    last.current = focused;
  }, [focused, q]);
}
