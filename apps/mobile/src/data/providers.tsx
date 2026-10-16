import type { Session } from '@supabase/supabase-js';
import { focusManager, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as Crypto from 'expo-crypto';
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { AppState, Platform } from 'react-native';

import { setUnauthorizedHandler } from '@/lib/api';
import { shouldRetry } from '@/lib/api-error';
import { signOut } from '@/lib/auth';
import { accountsAvailable } from '@/lib/env';
import { qk } from '@/lib/query-keys';
import { supabase } from '@/lib/supabase';
import { useSessionStore } from '@/store/session-store';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: shouldRetry, staleTime: 30_000, gcTime: 30 * 60_000 },
    mutations: { retry: 0 },
  },
});

/** Removes every personal query (constitution XI: sign-out purges cached personal data). */
export function purgeAccountCache() {
  for (const queryKey of [qk.allAccount(), ...qk.personalCatalog()]) {
    void queryClient.cancelQueries({ queryKey });
    queryClient.removeQueries({ queryKey });
  }
  queryClient.getMutationCache().clear();
  // Member-only chat photos live in expo-image's memory cache, keyed by URL only (D-232).
  void Image.clearMemoryCache();
}

/**
 * Opaque per-account tag for device-side flow flags (D-159): a SHA-256 of the account id,
 * so no raw account id is written to plain SQLite.
 */
async function accountTag(userId: string): Promise<string> {
  return Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, `cookcircle:${userId}`);
}

// Refetch on app foreground (React Native has no window focus).
focusManager.setEventListener((handleFocus) => {
  const sub = AppState.addEventListener('change', (state) => {
    if (Platform.OS !== 'web') handleFocus(state === 'active');
  });
  return () => sub.remove();
});

type AuthState = {
  ready: boolean;
  session: Session | null;
  userId: string | null;
  /** Hashed account id for device flags; null until computed. */
  userTag: string | null;
};
const AuthContext = createContext<AuthState>({
  ready: false,
  session: null,
  userId: null,
  userTag: null,
});

export function useAuth(): AuthState {
  return useContext(AuthContext);
}

let signingOut = false;

/** Sign out from anywhere: revoke, purge caches, return to Welcome. */
export async function signOutEverywhere() {
  if (signingOut) return;
  signingOut = true;
  try {
    await signOut();
  } finally {
    purgeAccountCache();
    useSessionStore.getState().clearAccountFlags();
    useSessionStore.getState().setMode('undecided');
    signingOut = false;
    try {
      if (router.canDismiss()) router.dismissAll();
      router.replace('/welcome');
    } catch {
      // Navigation not mounted yet; the tabs gate redirects to Welcome.
    }
  }
}

function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({
    ready: !accountsAvailable,
    session: null,
    userId: null,
    userTag: null,
  });

  useEffect(() => {
    if (!accountsAvailable) {
      // No Supabase key: accounts are hidden and the app runs as a guest (constitution XI).
      const { mode, setMode } = useSessionStore.getState();
      if (mode !== 'guest') setMode('guest');
      return;
    }
    let active = true;
    let currentUser: string | null = null;
    const apply = async (session: Session | null) => {
      const userId = session?.user.id ?? null;
      // A different user signing in must never see the previous user's cache.
      if (currentUser && currentUser !== userId) purgeAccountCache();
      currentUser = userId;
      const userTag = userId ? await accountTag(userId) : null;
      if (active && currentUser === userId) setState({ ready: true, session, userId, userTag });
    };
    supabase.auth.getSession().then(({ data }) => {
      if (!active) return;
      void apply(data.session);
      const { mode, setMode } = useSessionStore.getState();
      if (!data.session && mode === 'account') setMode('undecided');
    });
    const { data } = supabase.auth.onAuthStateChange((event, session) => {
      void apply(session);
      const { mode, setMode } = useSessionStore.getState();
      if (event === 'SIGNED_OUT') {
        purgeAccountCache();
        useSessionStore.getState().clearAccountFlags();
        if (mode === 'account') setMode('undecided');
      } else if (session && event === 'SIGNED_IN' && mode !== 'account') {
        setMode('account');
      }
    });
    setUnauthorizedHandler(() => {
      if (useSessionStore.getState().mode === 'account') void signOutEverywhere();
    });
    return () => {
      active = false;
      data.subscription.unsubscribe();
      setUnauthorizedHandler(null);
    };
  }, []);

  const value = useMemo(() => state, [state]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>{children}</AuthProvider>
    </QueryClientProvider>
  );
}
