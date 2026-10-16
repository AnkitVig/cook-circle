import * as Crypto from 'expo-crypto';

import { client } from 'api-client';

import { accountsAvailable, env } from './env';
import { supabase } from './supabase';

/**
 * Generated OpenAPI client (constitution VI) with the session's access token attached.
 * Mutations get an Idempotency-Key so retries never double-apply (constitution V); callers
 * that retry pass their own stable key (see lib/idempotency.ts).
 */
client.setConfig({ baseUrl: env.apiUrl });

let onUnauthorized: (() => void) | null = null;

/** Called once per 401 from an authenticated request: the session is no longer valid. */
export function setUnauthorizedHandler(fn: (() => void) | null) {
  onUnauthorized = fn;
}

client.interceptors.request.use(async (request) => {
  if (accountsAvailable) {
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token;
    if (token) request.headers.set('Authorization', `Bearer ${token}`);
  }
  if (request.method !== 'GET' && !request.headers.has('Idempotency-Key')) {
    request.headers.set('Idempotency-Key', newKey());
  }
  return request;
});

client.interceptors.response.use((response, request) => {
  if (response.status === 401 && request.headers.has('Authorization')) onUnauthorized?.();
  return response;
});

export function newKey(): string {
  return Crypto.randomUUID();
}

export { client };
