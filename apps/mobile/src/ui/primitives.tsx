import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type StyleProp,
  type TextProps,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView, type Edge } from 'react-native-safe-area-context';

import { radius, space, TOUCH, useTheme } from './theme';

type TxtVariant = 'display' | 'title' | 'heading' | 'body' | 'label' | 'caption';
type TxtTone = 'default' | 'muted' | 'primary' | 'success' | 'caution' | 'onPrimary';

const VARIANTS: Record<
  TxtVariant,
  { fontSize: number; lineHeight: number; fontWeight: '400' | '600' | '700' | '800' }
> = {
  display: { fontSize: 34, lineHeight: 40, fontWeight: '800' },
  title: { fontSize: 26, lineHeight: 32, fontWeight: '700' },
  heading: { fontSize: 18, lineHeight: 24, fontWeight: '700' },
  body: { fontSize: 16, lineHeight: 22, fontWeight: '400' },
  label: { fontSize: 15, lineHeight: 20, fontWeight: '600' },
  caption: { fontSize: 13, lineHeight: 18, fontWeight: '400' },
};

export function Txt({
  variant = 'body',
  tone = 'default',
  style,
  ...rest
}: TextProps & { variant?: TxtVariant; tone?: TxtTone }) {
  const t = useTheme();
  const color = {
    default: t.text,
    muted: t.textMuted,
    primary: t.primary,
    success: t.success,
    caution: t.caution,
    onPrimary: t.onPrimary,
  }[tone];
  return <Text style={[VARIANTS[variant], { color }, style]} {...rest} />;
}

/** Full-height screen with safe-area padding and optional scrolling. */
export function Screen({
  children,
  scroll = true,
  edges = ['top'],
  footer,
  contentStyle,
  refreshing,
  onRefresh,
}: {
  children: ReactNode;
  scroll?: boolean;
  edges?: Edge[];
  footer?: ReactNode;
  contentStyle?: StyleProp<ViewStyle>;
  /** Pull-to-refresh; also reachable through a visible retry/refresh control on each screen. */
  refreshing?: boolean;
  onRefresh?: () => void;
}) {
  const t = useTheme();
  const body = scroll ? (
    <ScrollView
      refreshControl={
        onRefresh ? (
          <RefreshControl
            refreshing={!!refreshing}
            onRefresh={onRefresh}
            tintColor={t.primary}
            colors={[t.primary]}
          />
        ) : undefined
      }
      contentContainerStyle={[styles.screenContent, contentStyle]}
      keyboardShouldPersistTaps="handled"
      contentInsetAdjustmentBehavior="automatic">
      {children}
    </ScrollView>
  ) : (
    <View style={[styles.screenContent, { flex: 1 }, contentStyle]}>{children}</View>
  );
  return (
    <SafeAreaView edges={edges} style={{ flex: 1, backgroundColor: t.bg }}>
      {body}
      {footer ? (
        <SafeAreaView
          edges={['bottom']}
          style={[styles.footer, { backgroundColor: t.bg, borderTopColor: t.border }]}>
          {footer}
        </SafeAreaView>
      ) : null}
    </SafeAreaView>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const t = useTheme();
  return (
    <View style={[styles.card, { backgroundColor: t.surface, borderColor: t.border }, style]}>
      {children}
    </View>
  );
}

export function Button({
  label,
  onPress,
  variant = 'primary',
  disabled,
  icon,
  accessibilityHint,
  accessibilityLabel,
  style,
}: {
  label: string;
  /** Spoken label when the visible label is a symbol (e.g. "‹"). */
  accessibilityLabel?: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  disabled?: boolean;
  icon?: string;
  accessibilityHint?: string;
  style?: StyleProp<ViewStyle>;
}) {
  const t = useTheme();
  const bg = {
    primary: t.primary,
    secondary: t.primarySoft,
    ghost: 'transparent',
    danger: 'transparent',
  }[variant];
  const fg = { primary: t.onPrimary, secondary: t.primary, ghost: t.primary, danger: t.danger }[
    variant
  ];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        {
          backgroundColor: pressed && variant === 'primary' ? t.primaryPressed : bg,
          opacity: disabled ? 0.45 : pressed ? 0.85 : 1,
        },
        variant === 'danger' && { borderWidth: 1, borderColor: t.danger },
        style,
      ]}>
      {icon ? <Text style={styles.buttonIcon}>{icon}</Text> : null}
      <Text style={[styles.buttonLabel, { color: fg }]}>{label}</Text>
    </Pressable>
  );
}

/** Small selectable pill. Multi-select uses checkbox semantics, single-select uses radio. */
export function Chip({
  label,
  emoji,
  selected,
  onPress,
  mode = 'checkbox',
}: {
  label: string;
  emoji?: string;
  selected: boolean;
  onPress: () => void;
  mode?: 'checkbox' | 'radio';
}) {
  const t = useTheme();
  return (
    <Pressable
      accessibilityRole={mode}
      accessibilityState={mode === 'checkbox' ? { checked: selected } : { selected }}
      accessibilityLabel={label}
      onPress={onPress}
      hitSlop={4}
      style={({ pressed }) => [
        styles.chip,
        {
          backgroundColor: selected ? t.primary : t.surface,
          borderColor: selected ? t.primary : t.border,
          opacity: pressed ? 0.8 : 1,
        },
      ]}>
      {emoji ? <Text style={styles.chipEmoji}>{emoji}</Text> : null}
      <Text style={[styles.chipLabel, { color: selected ? t.onPrimary : t.text }]}>{label}</Text>
    </Pressable>
  );
}

export function ChipRow({ children }: { children: ReactNode }) {
  return <View style={styles.chipRow}>{children}</View>;
}

/** Large tappable card for important choices (cuisines, diet, target mode). */
export function OptionCard({
  title,
  description,
  emoji,
  selected,
  onPress,
  mode = 'radio',
}: {
  title: string;
  description?: string;
  emoji?: string;
  selected: boolean;
  onPress: () => void;
  mode?: 'checkbox' | 'radio';
}) {
  const t = useTheme();
  return (
    <Pressable
      accessibilityRole={mode}
      accessibilityState={mode === 'checkbox' ? { checked: selected } : { selected }}
      accessibilityLabel={description ? `${title}. ${description}` : title}
      onPress={onPress}
      style={({ pressed }) => [
        styles.option,
        {
          backgroundColor: selected ? t.primarySoft : t.surface,
          borderColor: selected ? t.primary : t.border,
          opacity: pressed ? 0.85 : 1,
        },
      ]}>
      {emoji ? <Text style={styles.optionEmoji}>{emoji}</Text> : null}
      <View style={{ flex: 1 }}>
        <Txt variant="label">{title}</Txt>
        {description ? (
          <Txt variant="caption" tone="muted">
            {description}
          </Txt>
        ) : null}
      </View>
      <View
        style={[
          mode === 'radio' ? styles.radio : styles.check,
          {
            borderColor: selected ? t.primary : t.border,
            backgroundColor: selected ? t.primary : 'transparent',
          },
        ]}>
        {selected ? <Text style={[styles.checkMark, { color: t.onPrimary }]}>✓</Text> : null}
      </View>
    </Pressable>
  );
}

/** Number input with large +/- buttons; also adjustable by screen-reader swipe actions. */
export function Stepper({
  label,
  value,
  onChange,
  step = 1,
  min = 0,
  max = Number.MAX_SAFE_INTEGER,
  suffix,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  step?: number;
  min?: number;
  max?: number;
  suffix?: string;
}) {
  const t = useTheme();
  const { t: tr } = useTranslation();
  const clamp = (v: number) => Math.min(max, Math.max(min, v));
  const shown = suffix ? `${value} ${suffix}` : String(value);
  return (
    <View
      style={[styles.stepper, { backgroundColor: t.surface, borderColor: t.border }]}
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={label}
      accessibilityValue={{ text: shown }}
      accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
      onAccessibilityAction={(e) =>
        onChange(clamp(value + (e.nativeEvent.actionName === 'increment' ? step : -step)))
      }>
      <Txt variant="label" style={{ flex: 1 }}>
        {label}
      </Txt>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={tr('common.decrease', { label })}
        disabled={value <= min}
        onPress={() => onChange(clamp(value - step))}
        style={[
          styles.stepBtn,
          { backgroundColor: t.primarySoft, opacity: value <= min ? 0.4 : 1 },
        ]}>
        <Text style={[styles.stepBtnText, { color: t.primary }]}>−</Text>
      </Pressable>
      <Txt variant="heading" style={styles.stepValue}>
        {shown}
      </Txt>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={tr('common.increase', { label })}
        disabled={value >= max}
        onPress={() => onChange(clamp(value + step))}
        style={[
          styles.stepBtn,
          { backgroundColor: t.primarySoft, opacity: value >= max ? 0.4 : 1 },
        ]}>
        <Text style={[styles.stepBtnText, { color: t.primary }]}>+</Text>
      </Pressable>
    </View>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  const t = useTheme();
  return (
    <View
      accessibilityRole="radiogroup"
      style={[styles.segmented, { backgroundColor: t.surfaceAlt }]}>
      {options.map((o) => {
        const selected = o.value === value;
        return (
          <Pressable
            key={o.value}
            accessibilityRole="radio"
            accessibilityState={{ selected }}
            accessibilityLabel={o.label}
            onPress={() => onChange(o.value)}
            style={[
              styles.segment,
              selected && { backgroundColor: t.surface, borderColor: t.border, borderWidth: 1 },
            ]}>
            <Txt
              variant="label"
              tone={selected ? 'primary' : 'muted'}
              style={{ textAlign: 'center' }}>
              {o.label}
            </Txt>
          </Pressable>
        );
      })}
    </View>
  );
}

export function ProgressBar({ step, total }: { step: number; total: number }) {
  const t = useTheme();
  const { t: tr } = useTranslation();
  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel={tr('common.stepOf', { step, total })}
      accessibilityValue={{ min: 0, max: total, now: step }}
      style={styles.progress}>
      {Array.from({ length: total }, (_, i) => (
        <View
          key={i}
          style={[styles.progressSeg, { backgroundColor: i < step ? t.primary : t.border }]}
        />
      ))}
    </View>
  );
}

export function Pill({
  label,
  tone,
}: {
  label: string;
  tone: 'success' | 'caution' | 'neutral' | 'primary';
}) {
  const t = useTheme();
  const map = {
    success: [t.successSoft, t.success],
    caution: [t.cautionSoft, t.caution],
    neutral: [t.neutralSoft, t.textMuted],
    primary: [t.primarySoft, t.primary],
  } as const;
  const [bg, fg] = map[tone];
  return (
    <View style={[styles.pill, { backgroundColor: bg }]}>
      <Text style={[styles.pillText, { color: fg }]}>{label}</Text>
    </View>
  );
}

export function SectionTitle({ children, hint }: { children: ReactNode; hint?: string }) {
  return (
    <View style={{ marginTop: space.xl, marginBottom: space.md, gap: 2 }}>
      <Txt variant="heading" accessibilityRole="header">
        {children}
      </Txt>
      {hint ? (
        <Txt variant="caption" tone="muted">
          {hint}
        </Txt>
      ) : null}
    </View>
  );
}

export function EmptyState({
  emoji,
  title,
  body,
  children,
}: {
  emoji: string;
  title: string;
  body: string;
  children?: ReactNode;
}) {
  return (
    <View style={styles.empty}>
      <Text style={styles.emptyEmoji}>{emoji}</Text>
      <Txt variant="heading" style={{ textAlign: 'center' }}>
        {title}
      </Txt>
      <Txt tone="muted" style={{ textAlign: 'center' }}>
        {body}
      </Txt>
      <View style={{ gap: space.sm, alignSelf: 'stretch', marginTop: space.md }}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  screenContent: { padding: space.lg, paddingBottom: space.xxl * 2 },
  footer: {
    paddingHorizontal: space.lg,
    paddingTop: space.md,
    borderTopWidth: StyleSheet.hairlineWidth,
  },
  card: { borderRadius: radius.lg, borderWidth: 1, padding: space.lg },
  button: {
    minHeight: TOUCH + 4,
    borderRadius: radius.md,
    paddingHorizontal: space.xl,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
  },
  buttonIcon: { fontSize: 18 },
  buttonLabel: { fontSize: 17, fontWeight: '700' },
  chip: {
    minHeight: 40,
    borderRadius: radius.pill,
    borderWidth: 1,
    paddingHorizontal: space.md + 2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  chipEmoji: { fontSize: 16 },
  chipLabel: { fontSize: 15, fontWeight: '600' },
  chipRow: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  option: {
    minHeight: 64,
    borderRadius: radius.md,
    borderWidth: 1.5,
    padding: space.md + 2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
  },
  optionEmoji: { fontSize: 28 },
  radio: {
    width: 24,
    height: 24,
    borderRadius: 12,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  check: {
    width: 24,
    height: 24,
    borderRadius: 7,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  checkMark: { fontSize: 14, fontWeight: '800' },
  stepper: {
    minHeight: 64,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.md + 2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
  },
  stepBtn: {
    width: TOUCH - 4,
    height: TOUCH - 4,
    borderRadius: radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepBtnText: { fontSize: 24, fontWeight: '700', lineHeight: 28 },
  stepValue: { minWidth: 64, textAlign: 'center', fontVariant: ['tabular-nums'] },
  segmented: { flexDirection: 'row', borderRadius: radius.md, padding: 4, gap: 4 },
  segment: {
    flex: 1,
    minHeight: 44,
    borderRadius: radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.sm,
  },
  progress: { flexDirection: 'row', gap: 6 },
  progressSeg: { flex: 1, height: 6, borderRadius: 3 },
  pill: {
    borderRadius: radius.pill,
    paddingHorizontal: 10,
    paddingVertical: 4,
    alignSelf: 'flex-start',
  },
  pillText: { fontSize: 12, fontWeight: '700' },
  empty: {
    alignItems: 'center',
    gap: space.sm,
    paddingVertical: space.xxl,
    paddingHorizontal: space.lg,
  },
  emptyEmoji: { fontSize: 56, marginBottom: space.sm },
});
