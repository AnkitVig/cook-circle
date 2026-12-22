/**
 * Local cook reminders (E07-T04): opt-in, one daily time, never inside quiet hours, and the
 * text never mentions nutrition (constitution II). Pure, unit tested.
 */
export type ReminderSettings = {
  enabled: boolean;
  hour: number;
  minute: number;
  quietStart: number; // hour, 0–23
  quietEnd: number; // hour, 0–23 (exclusive)
};

export const DEFAULT_REMINDER: ReminderSettings = {
  enabled: false,
  hour: 17,
  minute: 0,
  quietStart: 21,
  quietEnd: 7,
};

/** True when `hour` falls inside [start, end), wrapping past midnight. Equal = no quiet hours. */
export function inQuietHours(hour: number, start: number, end: number): boolean {
  if (start === end) return false;
  return start < end ? hour >= start && hour < end : hour >= start || hour < end;
}

/** The reminder fires only when allowed; inside quiet hours nothing is scheduled. */
export function shouldSchedule(s: ReminderSettings): boolean {
  return s.enabled && !inQuietHours(s.hour, s.quietStart, s.quietEnd);
}

/** Notification content: generic, no nutrient values, no diary content. */
export function reminderContent(t: (k: string) => string) {
  return { title: t('reminders.notifTitle'), body: t('reminders.notifBody') };
}

const NUTRITION_WORDS = /\b(kcal|calorie|calories|protein|carb|carbs|fat|macro|macros|\d+\s?g)\b/i;

/** Guard used in tests and before scheduling: lock-screen text must not carry nutrition. */
export function containsNutrition(text: string): boolean {
  return NUTRITION_WORDS.test(text);
}
