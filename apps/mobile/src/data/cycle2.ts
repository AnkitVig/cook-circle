import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query';
import {
  acceptReceipt,
  addMealPlanItem,
  addReceiptLine,
  addShoppingItem,
  addShoppingItemsToPantry,
  createLeftovers,
  createMealPlan,
  createShoppingList,
  deleteMealPlanItem,
  deleteReceipt,
  deleteShoppingItem,
  discardLeftovers,
  exportShoppingListText,
  generateShoppingList,
  getConfig,
  getMealPlan,
  getReceipt,
  listLeftovers,
  listReceipts,
  listShoppingLists,
  getShoppingList,
  lookupBarcode,
  updateLeftovers,
  updateMealPlanItem,
  updateReceiptLine,
  updateShoppingItem,
  uploadReceipt,
  type AddToPantry,
  type LeftoverCreate,
  type LeftoverPatch,
  type LineCreate,
  type LinePatch,
  type PlanItemCreate,
  type PlanItemPatch,
  type ShoppingItemCreate,
  type ShoppingItemPatch,
} from 'api-client';

import { switchOn, type SwitchName } from '@/features/switches';
import { newKey } from '@/lib/api';
import { isApiError, unwrap } from '@/lib/api-error';
import { idempotencyHeaders } from '@/lib/idempotency';
import { qk } from '@/lib/query-keys';

import { useAccountUserId, useMode, useScope } from './hooks';

/** Explicit screen-held key when given (D-158), else stable per variables object. */
const idem = (vars: object) => idempotencyHeaders(vars, newKey);

function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: QueryKey[]) =>
    Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })));
}

// ---- Config switches ------------------------------------------------------------------------

export function useConfig() {
  return useQuery({
    queryKey: qk.config(),
    queryFn: () => unwrap(getConfig()),
    staleTime: 5 * 60_000,
  });
}

/** A switch's value; account mode only (guest mode never shows server features). */
export function useSwitch(name: SwitchName): boolean {
  const config = useConfig();
  const mode = useMode();
  if (mode !== 'account') return false;
  return switchOn(config.data?.switches, name);
}

// ---- Meal plans (household) ----------------------------------------------------------------

export function useMealPlan(weekStart: string) {
  const scope = useScope();
  return useQuery({
    queryKey: qk.mealPlan(scope ?? { userId: 'none' }, weekStart),
    queryFn: async () => {
      try {
        return await unwrap(getMealPlan({ path: { week_start: weekStart } }));
      } catch (e) {
        // No plan for this week yet: an empty week, not an error.
        if (isApiError(e, 'not_found')) return null;
        throw e;
      }
    },
    enabled: !!scope,
  });
}

function usePlanInvalidation() {
  const scope = useScope();
  const invalidate = useInvalidate();
  return () =>
    scope &&
    invalidate(
      [...qk.account(scope.userId), 'household', scope.householdId ?? 'none', 'meal-plan'],
      qk.availability(scope),
      qk.shoppingLists(scope),
    );
}

export function useAddPlanItem() {
  const refresh = usePlanInvalidation();
  return useMutation({
    mutationFn: async (v: { weekStart: string; body: PlanItemCreate; key: string }) => {
      // Creating the week is idempotent (PUT returns the existing plan).
      await unwrap(createMealPlan({ path: { week_start: v.weekStart } }));
      return unwrap(
        addMealPlanItem({ path: { week_start: v.weekStart }, body: v.body, headers: idem(v) }),
      );
    },
    onSettled: () => refresh(),
  });
}

export function useUpdatePlanItem() {
  const refresh = usePlanInvalidation();
  return useMutation({
    mutationFn: (v: { id: string; patch: PlanItemPatch }) =>
      unwrap(updateMealPlanItem({ path: { item_id: v.id }, body: v.patch })),
    onSettled: () => refresh(),
  });
}

export function useDeletePlanItem() {
  const refresh = usePlanInvalidation();
  return useMutation({
    mutationFn: (v: { id: string }) => unwrap(deleteMealPlanItem({ path: { item_id: v.id } })),
    onSettled: () => refresh(),
  });
}

// ---- Shopping lists (household) --------------------------------------------------------------

export function useShoppingLists() {
  const scope = useScope();
  return useQuery({
    queryKey: qk.shoppingLists(scope ?? { userId: 'none' }),
    queryFn: () => unwrap(listShoppingLists()),
    enabled: !!scope,
  });
}

export function useShoppingList(id: string | undefined) {
  const scope = useScope();
  return useQuery({
    queryKey: qk.shoppingList(scope ?? { userId: 'none' }, id ?? ''),
    queryFn: () => unwrap(getShoppingList({ path: { list_id: id! } })),
    enabled: !!scope && !!id,
  });
}

function useShoppingMutation<V extends object, R>(fn: (v: V) => Promise<R>, pantry = false) {
  const scope = useScope();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    onSettled: () => {
      if (!scope) return;
      const keys: QueryKey[] = [qk.shoppingLists(scope)];
      if (pantry) keys.push(qk.pantry(scope), qk.household(scope), qk.availability(scope));
      return invalidate(...keys);
    },
  });
}

export const useGenerateShoppingList = () =>
  useShoppingMutation((v: { weekStart: string; key: string }) =>
    unwrap(generateShoppingList({ path: { week_start: v.weekStart }, headers: idem(v) })),
  );
export const useCreateShoppingList = () =>
  useShoppingMutation((v: { title: string; key: string }) =>
    unwrap(createShoppingList({ body: { title: v.title }, headers: idem(v) })),
  );
export const useAddShoppingItem = () =>
  useShoppingMutation((v: { listId: string; body: ShoppingItemCreate; key: string }) =>
    unwrap(addShoppingItem({ path: { list_id: v.listId }, body: v.body, headers: idem(v) })),
  );
export const useUpdateShoppingItem = () =>
  useShoppingMutation((v: { listId: string; itemId: string; patch: ShoppingItemPatch }) =>
    unwrap(updateShoppingItem({ path: { list_id: v.listId, item_id: v.itemId }, body: v.patch })),
  );
export const useDeleteShoppingItem = () =>
  useShoppingMutation((v: { listId: string; itemId: string }) =>
    unwrap(deleteShoppingItem({ path: { list_id: v.listId, item_id: v.itemId } })),
  );
/** The only stock write from shopping: explicit, idempotent (D-123). */
export const useAddBoughtToPantry = () =>
  useShoppingMutation(
    (v: { listId: string; body: AddToPantry; key: string }) =>
      unwrap(
        addShoppingItemsToPantry({ path: { list_id: v.listId }, body: v.body, headers: idem(v) }),
      ),
    true,
  );

export async function shoppingListText(listId: string): Promise<string> {
  const text = await unwrap(exportShoppingListText({ path: { list_id: listId } }));
  return typeof text === 'string' ? text : String(text ?? '');
}

// ---- Leftovers (household) -------------------------------------------------------------------

export function useLeftovers() {
  const scope = useScope();
  return useQuery({
    queryKey: qk.leftovers(scope ?? { userId: 'none' }),
    queryFn: () => unwrap(listLeftovers()),
    enabled: !!scope,
  });
}

function useLeftoverMutation<V extends object, R>(fn: (v: V) => Promise<R>) {
  const scope = useScope();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    onSettled: () => scope && invalidate(qk.leftovers(scope), qk.cookEvents(scope)),
  });
}

export const useCreateLeftovers = () =>
  useLeftoverMutation((v: { body: LeftoverCreate; key: string }) =>
    unwrap(createLeftovers({ body: v.body, headers: idem(v) })),
  );
export const useUpdateLeftovers = () =>
  useLeftoverMutation((v: { id: string; patch: LeftoverPatch }) =>
    unwrap(updateLeftovers({ path: { batch_id: v.id }, body: v.patch })),
  );
export const useDiscardLeftovers = () =>
  useLeftoverMutation((v: { id: string }) =>
    unwrap(discardLeftovers({ path: { batch_id: v.id } })),
  );

// ---- Receipts (private to the uploader) ------------------------------------------------------

export function useReceipts(enabled: boolean) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.receipts(userId ?? 'none'),
    queryFn: () => unwrap(listReceipts()),
    enabled: !!userId && enabled,
  });
}

export function useReceipt(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.receipt(userId ?? 'none', id ?? ''),
    queryFn: () => unwrap(getReceipt({ path: { receipt_id: id! } })),
    enabled: !!userId && !!id,
    // While the photo is being read, check again every few seconds.
    refetchInterval: (q) => (q.state.data?.status === 'processing' ? 3000 : false),
  });
}

function useReceiptMutation<V extends object, R>(fn: (v: V) => Promise<R>, pantry = false) {
  const userId = useAccountUserId();
  const scope = useScope();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (data) => {
      // Write the returned receipt straight into its cache entry when it still exists.
      const out = data as { id?: string; receipt?: { id: string } } | undefined;
      const receipt = out?.receipt ?? (out?.id ? out : null);
      if (userId && receipt && 'id' in receipt && receipt.id) {
        const key = qk.receipt(userId, receipt.id);
        if (qc.getQueryData(key) !== undefined) qc.setQueryData(key, receipt);
      }
    },
    onSettled: () => {
      if (!userId) return;
      void qc.invalidateQueries({ queryKey: qk.receipts(userId) });
      if (pantry && scope) {
        void qc.invalidateQueries({ queryKey: qk.pantry(scope) });
        void qc.invalidateQueries({ queryKey: qk.household(scope) });
      }
    },
  });
}

export const useUploadReceipt = () =>
  useReceiptMutation((v: { bytes: Uint8Array; contentType: string }) =>
    unwrap(
      uploadReceipt({
        // React Native's fetch sends typed arrays as the raw request body.
        body: v.bytes as unknown as Blob,
        headers: { 'content-type': v.contentType },
      }),
    ),
  );
export const useUpdateReceiptLine = () =>
  useReceiptMutation((v: { receiptId: string; lineId: string; patch: LinePatch }) =>
    unwrap(
      updateReceiptLine({ path: { receipt_id: v.receiptId, line_id: v.lineId }, body: v.patch }),
    ),
  );
export const useAddReceiptLine = () =>
  useReceiptMutation((v: { receiptId: string; body: LineCreate }) =>
    unwrap(addReceiptLine({ path: { receipt_id: v.receiptId }, body: v.body })),
  );
export const useAcceptReceipt = () =>
  useReceiptMutation(
    (v: { receiptId: string; key: string }) =>
      unwrap(acceptReceipt({ path: { receipt_id: v.receiptId }, body: {}, headers: idem(v) })),
    true,
  );
export const useDeleteReceipt = () =>
  useReceiptMutation((v: { receiptId: string }) =>
    unwrap(deleteReceipt({ path: { receipt_id: v.receiptId } })),
  );

// ---- Barcode (private lookup) ----------------------------------------------------------------

export function useBarcode(gtin: string | null) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: qk.barcode(userId ?? 'none', gtin ?? ''),
    queryFn: () => unwrap(lookupBarcode({ path: { gtin: gtin! } })),
    enabled: !!userId && !!gtin,
    retry: false,
    staleTime: 60 * 60_000,
  });
}
