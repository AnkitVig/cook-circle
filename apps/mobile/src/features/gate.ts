import type { Href } from 'expo-router';

import { useMe } from '@/data/hooks';
import { useAuth } from '@/data/providers';
import { useAppStore } from '@/store/app-store';
import { useSessionStore } from '@/store/session-store';

import { hasGuestData } from './guest-import';

export type Gate =
  | { kind: 'ready' }
  | { kind: 'loading' }
  | { kind: 'error'; error: unknown; retry: () => void }
  | { kind: 'redirect'; href: Href };

/**
 * Where the app should be, given the chosen mode and account state. Order for accounts:
 * age gate → consent → one-time guest import → onboarding → tabs.
 */
export function useGate(): Gate {
  const mode = useSessionStore((s) => s.mode);
  const consentReviewedTag = useSessionStore((s) => s.consentReviewedTag);
  const importOffered = useSessionStore((s) => s.guestImportOffered);
  const guest = useAppStore();
  const auth = useAuth();
  const me = useMe();

  if (mode === 'undecided') return { kind: 'redirect', href: '/welcome' };
  if (mode === 'guest') {
    return guest.onboarded ? { kind: 'ready' } : { kind: 'redirect', href: '/onboarding' };
  }
  if (!auth.ready) return { kind: 'loading' };
  if (!auth.userId) return { kind: 'redirect', href: '/welcome' };
  if (!auth.userTag) return { kind: 'loading' };
  if (me.isPending) return { kind: 'loading' };
  if (me.isError || !me.data) return { kind: 'error', error: me.error, retry: () => me.refetch() };
  const profile = me.data.profile;
  if (!profile.adult_attested) return { kind: 'redirect', href: '/auth/age' };
  if (consentReviewedTag !== auth.userTag) return { kind: 'redirect', href: '/auth/consent' };
  if (!importOffered && hasGuestData(guest)) return { kind: 'redirect', href: '/auth/import' };
  if (!profile.onboarded) return { kind: 'redirect', href: '/onboarding' };
  return { kind: 'ready' };
}
