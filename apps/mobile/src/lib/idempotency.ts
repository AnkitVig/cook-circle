/**
 * One logical mutation = one Idempotency-Key (constitution V, D-112).
 *
 * TanStack Query calls `mutationFn` again with the *same variables object* when it retries,
 * so keying on object identity gives every retry the same key, while a new user action
 * (a new variables object) always gets a fresh one.
 */
const keys = new WeakMap<object, string>();

export function idempotencyKeyFor(variables: object, makeKey: () => string): string {
  let key = keys.get(variables);
  if (!key) {
    key = makeKey();
    keys.set(variables, key);
  }
  return key;
}

export function idempotencyHeaders(variables: object, makeKey: () => string) {
  return { 'Idempotency-Key': idempotencyKeyFor(variables, makeKey) };
}
