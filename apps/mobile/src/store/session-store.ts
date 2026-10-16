import Storage from 'expo-sqlite/kv-store';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

/**
 * Which experience the person chose (D-093): a guest keeps everything on the device;
 * an account syncs to the household API. The auth session itself lives in SecureStore;
 * nothing personal is stored here, only UI flow flags.
 */
export type Mode = 'undecided' | 'guest' | 'account';

type SessionState = {
  mode: Mode;
  guestImportOffered: boolean;
  /** Account ids (opaque) that have seen the consent screen on this device. */
  consentReviewedFor: string[];
  setMode: (mode: Mode) => void;
  markImportOffered: () => void;
  markConsentReviewed: (userId: string) => void;
};

export const useSessionStore = create<SessionState>()(
  persist(
    (set) => ({
      mode: 'undecided',
      guestImportOffered: false,
      consentReviewedFor: [],
      setMode: (mode) => set({ mode }),
      markImportOffered: () => set({ guestImportOffered: true }),
      markConsentReviewed: (userId) =>
        set((s) => ({
          consentReviewedFor: s.consentReviewedFor.includes(userId)
            ? s.consentReviewedFor
            : [...s.consentReviewedFor, userId],
        })),
    }),
    {
      name: 'cookcircle-session-mode',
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
