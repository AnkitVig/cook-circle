import * as Notifications from 'expo-notifications';
import Storage from 'expo-sqlite/kv-store';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import {
  containsNutrition,
  DEFAULT_REMINDER,
  reminderContent,
  shouldSchedule,
  type ReminderSettings,
} from '@/features/reminders-model';

/**
 * Local cook reminders (E07-T04, D-184). Scheduled on this device only, opt-in, never
 * inside quiet hours, and the notification text is generic: no nutrition, no diary content.
 */
const ID = 'cookcircle.cook-reminder';

export const useReminderStore = create<
  ReminderSettings & { set: (patch: Partial<ReminderSettings>) => void }
>()(
  persist((set) => ({ ...DEFAULT_REMINDER, set: (patch) => set(patch) }), {
    name: 'cookcircle-reminders',
    partialize: ({ enabled, hour, minute, quietStart, quietEnd }) => ({
      enabled,
      hour,
      minute,
      quietStart,
      quietEnd,
    }),
    storage: createJSONStorage(() => ({
      getItem: (key) => Storage.getItemSync(key),
      setItem: (key, value) => Storage.setItemSync(key, value),
      removeItem: (key) => {
        Storage.removeItemSync(key);
      },
    })),
  }),
);

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

export type ApplyResult = 'scheduled' | 'off' | 'quiet' | 'denied';

/** Cancels the reminder and, when allowed, schedules it again for the chosen time. */
export async function applyReminder(
  s: ReminderSettings,
  t: (key: string) => string,
): Promise<ApplyResult> {
  await Notifications.cancelScheduledNotificationAsync(ID).catch(() => {});
  if (!s.enabled) return 'off';
  if (!shouldSchedule(s)) return 'quiet';
  let perm = await Notifications.getPermissionsAsync();
  if (!perm.granted && perm.canAskAgain) perm = await Notifications.requestPermissionsAsync();
  if (!perm.granted) return 'denied';
  const content = reminderContent(t);
  // Belt and braces: lock-screen text must never carry nutrition (constitution II).
  if (containsNutrition(`${content.title} ${content.body}`)) return 'off';
  await Notifications.scheduleNotificationAsync({
    identifier: ID,
    content: { ...content, sound: false },
    trigger: {
      type: Notifications.SchedulableTriggerInputTypes.DAILY,
      hour: s.hour,
      minute: s.minute,
    },
  });
  return 'scheduled';
}
