import type { Session } from '@supabase/supabase-js';
import { focusManager, QueryClient, QueryClientProvider } from '@tanstack/react-query';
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
  queryClient.cancelQueries({ queryKey: qk.allAccount() });
  queryClient.removeQueries({ queryKey: qk.allAccount() });
  queryClient.getMutationCache().clear();
}

// Refetch on app foreground (React Native has no window focus).
focusManager.setEventListener((handleFocus) => {
  const sub = AppState.addEventListener('change', (state) => {
    if (Platform.OS !== 'web') handleFocus(state === 'active');
  });
  return () => sub.remove();
});

type AuthState = { ready: boolean; session: Session | null; userId: string | null };
const AuthContext = createContext<AuthState>({ ready: false, session: null, userId: null });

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
  });

  useEffect(() => {
    if (!accountsAvailable) {
      // No Supabase key: accounts are hidden and the app runs as a guest (constitution XI).
      const { mode, setMode } = useSessionStore.getState();
      if (mode !== 'guest') setMode('guest');
      return;
    }
    let active = true;
    supabase.auth.getSession().then(({ data }) => {
      if (!active) return;
      const session = data.session;
      setState({ ready: true, session, userId: session?.user.id ?? null });
      const { mode, setMode } = useSessionStore.getState();
      if (!session && mode === 'account') setMode('undecided');
    });
    const { data } = supabase.auth.onAuthStateChange((event, session) => {
      setState((prev) => {
        // A different user signing in must never see the previous user's cache.
        if (prev.userId && prev.userId !== (session?.user.id ?? null)) purgeAccountCache();
        return { ready: true, session, userId: session?.user.id ?? null };
      });
      const { mode, setMode } = useSessionStore.getState();
      if (event === 'SIGNED_OUT') {
        purgeAccountCache();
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
