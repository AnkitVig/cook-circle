import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';

import { Txt } from '@/ui/primitives';
import { radius, space, TOUCH, useTheme } from '@/ui/theme';

import { startFrom, timeLabel } from './gathering-model';

/**
 * Big −/+ steppers for a day and a time (spec 020 T026). No tiny wheels or calendars to
 * fiddle with; each row is an adjustable control for screen readers, with button alternatives.
 */
function StepRow({
  label,
  shown,
  onStep,
  canDown,
  canUp,
}: {
  label: string;
  shown: string;
  onStep: (dir: 1 | -1) => void;
  canDown: boolean;
  canUp: boolean;
}) {
  const theme = useTheme();
  const { t } = useTranslation();
  return (
    <View
      style={[styles.row, { backgroundColor: theme.surface, borderColor: theme.border }]}
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={label}
      accessibilityValue={{ text: shown }}
      accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
      onAccessibilityAction={(e) => {
        const up = e.nativeEvent.actionName === 'increment';
        if (up ? canUp : canDown) onStep(up ? 1 : -1);
      }}>
      <View style={{ flex: 1 }}>
        <Txt variant="caption" tone="muted">
          {label}
        </Txt>
        <Txt variant="heading">{shown}</Txt>
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('common.decrease', { label })}
        disabled={!canDown}
        onPress={() => onStep(-1)}
        style={[styles.btn, { borderColor: theme.border, opacity: canDown ? 1 : 0.4 }]}>
        <Txt variant="heading">−</Txt>
      </Pressable>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('common.increase', { label })}
        disabled={!canUp}
        onPress={() => onStep(1)}
        style={[styles.btn, { borderColor: theme.border, opacity: canUp ? 1 : 0.4 }]}>
        <Txt variant="heading">+</Txt>
      </Pressable>
    </View>
  );
}

export function DateTimeStepper({
  dayOffset,
  minutes,
  onChange,
  maxDays = 90,
}: {
  dayOffset: number;
  minutes: number;
  onChange: (v: { dayOffset: number; minutes: number }) => void;
  maxDays?: number;
}) {
  const { t, i18n } = useTranslation();
  const day = startFrom(dayOffset, 0);
  const dayShown =
    dayOffset === 0
      ? t('gatherings.today')
      : dayOffset === 1
        ? t('gatherings.tomorrow')
        : day.toLocaleDateString(i18n.language, {
            weekday: 'long',
            month: 'long',
            day: 'numeric',
          });
  return (
    <View style={{ gap: space.sm }}>
      <StepRow
        label={t('gatherings.day')}
        shown={dayShown}
        canDown={dayOffset > 0}
        canUp={dayOffset < maxDays}
        onStep={(d) => onChange({ dayOffset: dayOffset + d, minutes })}
      />
      <StepRow
        label={t('gatherings.time')}
        shown={timeLabel(minutes, i18n.language)}
        canDown={minutes > 0}
        canUp={minutes < 23 * 60 + 45}
        onStep={(d) => onChange({ dayOffset, minutes: minutes + d * 15 })}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    borderWidth: 1,
    borderRadius: radius.md,
    padding: space.md,
  },
  btn: {
    minWidth: TOUCH,
    minHeight: TOUCH,
    borderRadius: radius.pill,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
