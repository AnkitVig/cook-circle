import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Linking, View } from 'react-native';

import { inQuietHours } from '@/features/reminders-model';
import { applyReminder, useReminderStore, type ApplyResult } from '@/lib/reminders';
import { Banner, ToggleRow } from '@/ui/kit';
import { Button, Chip, ChipRow, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const TIMES = [16, 17, 18, 19, 20];
const QUIET_START = [20, 21, 22, 23];
const QUIET_END = [6, 7, 8, 9];

const hourLabel = (h: number) =>
  new Date(2000, 0, 1, h, 0).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

/** Cook reminders on this device (E07-T04): opt-in, quiet hours, no nutrition in the text. */
export default function RemindersScreen() {
  const { t } = useTranslation();
  const s = useReminderStore();
  const [result, setResult] = useState<ApplyResult | null>(null);

  const update = async (patch: Partial<typeof s>) => {
    s.set(patch);
    const next = { ...useReminderStore.getState(), ...patch };
    setResult(await applyReminder(next, t).catch(() => 'off' as const));
  };

  const quiet = inQuietHours(s.hour, s.quietStart, s.quietEnd);

  return (
    <Screen edges={[]}>
      <Txt tone="muted" style={{ marginBottom: space.lg }}>
        {t('reminders.body')}
      </Txt>
      <ToggleRow
        title={t('reminders.toggle')}
        description={t('reminders.toggleDesc')}
        value={s.enabled}
        onChange={(v) => void update({ enabled: v })}
      />

      <SectionTitle>{t('reminders.time')}</SectionTitle>
      <View accessibilityRole="radiogroup">
        <ChipRow>
          {TIMES.map((h) => (
            <Chip
              key={h}
              mode="radio"
              label={hourLabel(h)}
              selected={s.hour === h}
              onPress={() => void update({ hour: h, minute: 0 })}
            />
          ))}
        </ChipRow>
      </View>

      <SectionTitle hint={t('reminders.quietHint')}>{t('reminders.quietStart')}</SectionTitle>
      <View accessibilityRole="radiogroup">
        <ChipRow>
          {QUIET_START.map((h) => (
            <Chip
              key={h}
              mode="radio"
              label={hourLabel(h)}
              selected={s.quietStart === h}
              onPress={() => void update({ quietStart: h })}
            />
          ))}
        </ChipRow>
      </View>
      <SectionTitle>{t('reminders.quietEnd')}</SectionTitle>
      <View accessibilityRole="radiogroup">
        <ChipRow>
          {QUIET_END.map((h) => (
            <Chip
              key={h}
              mode="radio"
              label={hourLabel(h)}
              selected={s.quietEnd === h}
              onPress={() => void update({ quietEnd: h })}
            />
          ))}
        </ChipRow>
      </View>

      <View style={{ marginTop: space.lg, gap: space.sm }}>
        {s.enabled && quiet ? (
          <Banner tone="caution" icon="🌙">
            {t('reminders.inQuiet')}
          </Banner>
        ) : null}
        {result === 'scheduled' ? (
          <Banner tone="success" icon="⏰">
            {t('reminders.scheduled', { time: hourLabel(s.hour) })}
          </Banner>
        ) : null}
        {result === 'denied' ? (
          <>
            <Banner tone="caution" icon="🔕">
              {t('reminders.denied')}
            </Banner>
            <Button
              variant="ghost"
              label={t('receipts.openSettings')}
              onPress={() => Linking.openSettings()}
            />
          </>
        ) : null}
        <Txt variant="caption" tone="muted">
          {t('notifications.privacy')}
        </Txt>
      </View>
    </Screen>
  );
}
