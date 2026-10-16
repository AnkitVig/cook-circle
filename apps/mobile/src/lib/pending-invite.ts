import * as SecureStore from 'expo-secure-store';

/**
 * An invite link opened while signed out is kept until sign-in finishes, so
 * `/invite/{token}` → sign in → accept works (E02-T05, D-159). The token is a bearer secret,
 * so it lives in the keychain, expires after a day, and is removed once offered.
 */
const KEY = 'cookcircle.pending_invite';
const TTL_MS = 24 * 60 * 60 * 1000;
const OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY,
};

export async function savePendingInvite(token: string): Promise<void> {
  await SecureStore.setItemAsync(KEY, JSON.stringify({ token, at: Date.now() }), OPTIONS);
}

/** Returns the pending token (if fresh) and removes it. */
export async function takePendingInvite(): Promise<string | null> {
  const raw = await SecureStore.getItemAsync(KEY, OPTIONS);
  if (!raw) return null;
  await SecureStore.deleteItemAsync(KEY, OPTIONS);
  try {
    const { token, at } = JSON.parse(raw) as { token?: string; at?: number };
    return token && at && Date.now() - at < TTL_MS ? token : null;
  } catch {
    return null;
  }
}
