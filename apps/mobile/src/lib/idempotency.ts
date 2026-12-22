/**
 * One logical action = one Idempotency-Key (constitution V, D-112, D-158).
 *
 * A request can time out or fail with a 5xx after the server committed it. When the person
 * taps again, the retry must carry the *same* key so the server replays the stored result
 * instead of deducting stock or logging intake twice. So the key lives with the screen's
 * action, not with the request: it is reused until the action succeeds, and replaced only
 * when the inputs change (different amounts, accept_shortfall, portions…).
 */
export class ActionKey {
  private key: string | null = null;
  private signature: string | null = null;

  constructor(private readonly makeKey: () => string) {}

  /** The key for an attempt with these inputs; same inputs and no success yet → same key. */
  for(signature: string): string {
    if (this.key === null || this.signature !== signature) {
      this.key = this.makeKey();
      this.signature = signature;
    }
    return this.key;
  }

  /** Call after the server confirmed the action; the next attempt is a new action. */
  succeeded(): void {
    this.key = null;
    this.signature = null;
  }
}

/** Stable JSON signature for an action's inputs (object key order doesn't matter). */
export function signatureOf(value: unknown): string {
  const norm = (v: unknown): unknown => {
    if (Array.isArray(v)) return v.map(norm);
    if (v && typeof v === 'object') {
      return Object.fromEntries(
        Object.keys(v as Record<string, unknown>)
          .sort()
          .map((k) => [k, norm((v as Record<string, unknown>)[k])]),
      );
    }
    return v;
  };
  return JSON.stringify(norm(value) ?? null);
}

/**
 * Fallback for mutations without a screen-held key: TanStack calls `mutationFn` again with
 * the same variables object on automatic retries, so keying on object identity keeps those
 * retries on one key. Shared-stock and intake actions pass an explicit `key` instead.
 */
const keys = new WeakMap<object, string>();

export function idempotencyKeyFor(variables: object, makeKey: () => string): string {
  const explicit = (variables as { key?: unknown }).key;
  if (typeof explicit === 'string' && explicit) return explicit;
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
