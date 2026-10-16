import Storage from 'expo-sqlite/kv-store';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

/**
 * Which experience the person chose (D-093): a guest keeps everything on the device;
 * an account syncs to the household API. The auth session itself lives in SecureStore.
 */
export type Mode = 'undecided' | 'guest' | 'account';

type SessionState = {
  mode: Mode;
  guestImportOffered: boolean;
  setMode: (mode: Mode) => void;
  markImportOffered: () => void;
};

export const useSessionStore = create<SessionState>()(
  persist(
    (set) => ({
      mode: 'undecided',
      guestImportOffered: false,
      setMode: (mode) => set({ mode }),
      markImportOffered: () => set({ guestImportOffered: true }),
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
