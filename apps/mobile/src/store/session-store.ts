import Storage from 'expo-sqlite/kv-store';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

/**
 * Which experience the person chose (D-093): a guest keeps everything on the device;
 * an account syncs to the household API. The auth session itself lives in SecureStore.
 * Only UI flow flags live here; no raw account ids (D-159).
 */
export type Mode = 'undecided' | 'guest' | 'account';

type SessionState = {
  mode: Mode;
  guestImportOffered: boolean;
  /** Hashed account tag that has seen the consent screen; cleared on sign-out. */
  consentReviewedTag: string | null;
  setMode: (mode: Mode) => void;
  markImportOffered: () => void;
  markConsentReviewed: (userTag: string) => void;
  clearAccountFlags: () => void;
};

export const useSessionStore = create<SessionState>()(
  persist(
    (set) => ({
      mode: 'undecided',
      guestImportOffered: false,
      consentReviewedTag: null,
      setMode: (mode) => set({ mode }),
      markImportOffered: () => set({ guestImportOffered: true }),
      markConsentReviewed: (userTag) => set({ consentReviewedTag: userTag }),
      clearAccountFlags: () => set({ consentReviewedTag: null }),
    }),
    {
      name: 'cookcircle-session-mode',
      version: 1,
      // v0 stored raw account ids in `consentReviewedFor`; drop them.
      migrate: (persisted) => {
        const { mode, guestImportOffered } = (persisted ?? {}) as Partial<SessionState>;
        return {
          mode: mode ?? 'undecided',
          guestImportOffered: guestImportOffered ?? false,
          consentReviewedTag: null,
        } as SessionState;
      },
      partialize: (s) => ({
        mode: s.mode,
        guestImportOffered: s.guestImportOffered,
        consentReviewedTag: s.consentReviewedTag,
      }),
      storage: createJSONStorage(() => ({
        getItem: (key) => Storage.getItemSync(key),
        setItem: (key, value) => Storage.setItemSync(key, value),
        removeItem: (key) => {
          Storage.removeItemSync(key);
        },
      })),
    },
  ),
);

/**
 * Email address between the email and code screens. Memory only: never in route params
 * (which can end up in navigation state and logs) and never on disk.
 */
let pendingEmail: string | null = null;
export const emailHandoff = {
  set: (email: string) => {
    pendingEmail = email;
  },
  get: () => pendingEmail,
  clear: () => {
    pendingEmail = null;
  },
};
