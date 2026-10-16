'use client';

import { useCallback, useEffect, useState } from 'react';

function uuid(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/**
 * One Idempotency-Key per intended write. Retries and double submits reuse it (the API
 * replays the first result); a new key is minted after a success so the next write is new.
 */
export function useIdempotencyKey(succeeded?: unknown): string {
  const [key, setKey] = useState('');
  const renew = useCallback(() => setKey(uuid()), []);
  // Generated on the client after mount so server and client markup match.
  // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time client-only value
  useEffect(renew, [renew, succeeded]);
  return key;
}
