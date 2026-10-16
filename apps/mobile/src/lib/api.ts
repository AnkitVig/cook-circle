import * as Crypto from 'expo-crypto';

import { client } from 'api-client';

import { env } from './env';
import { supabase } from './supabase';

/**
 * Generated OpenAPI client (constitution VI) with the session's access token attached.
 * Mutations get an Idempotency-Key so retries never double-apply (constitution V).
 */
client.setConfig({ baseUrl: env.apiUrl });

client.interceptors.request.use(async (request) => {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (token) request.headers.set('Authorization', `Bearer ${token}`);
  if (request.method !== 'GET' && !request.headers.has('Idempotency-Key')) {
    request.headers.set('Idempotency-Key', newKey());
  }
  return request;
});

export function newKey(): string {
  return Crypto.randomUUID();
}

export { client };
