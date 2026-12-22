import { useState } from 'react';

import { newKey } from './api';
import { ActionKey } from './idempotency';

/** Screen-held idempotency key for one logical action (D-158). Stable across re-renders. */
export function useActionKey(): ActionKey {
  const [key] = useState(() => new ActionKey(newKey));
  return key;
}
