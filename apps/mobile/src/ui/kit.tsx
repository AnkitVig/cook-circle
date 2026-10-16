import { useEffect, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AccessibilityInfo,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
  type KeyboardTypeOptions,
  type StyleProp,
  type TextInputProps,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, Card, Txt } from './primitives';
import { radius, space, TOUCH, useTheme } from './theme';

/** True when the OS "reduce motion" setting is on; animations are skipped then. */
export function useReduceMotion(): boolean {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    let mounted = true;
    AccessibilityInfo.isReduceMotionEnabled().then((v) => mounted && setReduce(v));
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduce);
    return () => {
      mounted = false;
      sub.remove();
    };
  }, []);
  return reduce;
}

/** Static placeholder block (no shimmer, so nothing moves for reduced-motion users). */
export function Skeleton({
  height = 16,
  width = '100%',
  style,
}: {
  height?: number;
  width?: number | `${number}%`;
  style?: StyleProp<ViewStyle>;
}) {
  const t = useTheme();
  return (
    <View
      style={[{ height, width, borderRadius: radius.sm, backgroundColor: t.neutralSoft }, style]}
    />
  );
}

export function SkeletonList({ count = 3, height = 120 }: { count?: number; height?: number }) {
  const { t } = useTranslation();
  return (
    <View
      accessible
      accessibilityRole="progressbar"
      accessibilityLabel={t('common.loading')}
      style={{ gap: space.md }}>
      {Array.from({ length: count }, (_, i) => (
        <Card key={i} style={{ gap: space.sm }}>
          <Skeleton height={20} width="60%" />
          <Skeleton height={12} width="40%" />
          <Skeleton height={height - 60} />
        </Card>
      ))}
    </View>
  );
}

export function ErrorState({
  title,
  body,
  onRetry,
}: {
  title?: string;
  body?: string;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Card style={{ gap: space.sm, alignItems: 'flex-start' }}>
      <Txt variant="heading" accessibilityRole="header">
        {title ?? t('errors.title')}
      </Txt>
      <Txt tone="muted">{body ?? t('errors.body')}</Txt>
      {onRetry ? <Button variant="secondary" label={t('common.retry')} onPress={onRetry} /> : null}
    </Card>
  );
}

export function Banner({
  children,
  tone = 'neutral',
  icon,
}: {
  children: ReactNode;
  tone?: 'neutral' | 'caution' | 'primary' | 'success';
  icon?: string;
}) {
  const t = useTheme();
  const bg = {
    neutral: t.neutralSoft,
    caution: t.cautionSoft,
    primary: t.primarySoft,
    success: t.successSoft,
  }[tone];
  return (
    <View style={[styles.banner, { backgroundColor: bg }]} accessible accessibilityRole="text">
      {icon ? (
        <Text style={{ fontSize: 18 }} accessible={false}>
          {icon}
        </Text>
      ) : null}
      <View style={{ flex: 1 }}>
        {typeof children === 'string' ? <Txt variant="caption">{children}</Txt> : children}
      </View>
    </View>
  );
}

export function TextField({
  label,
  hint,
  error,
  keyboardType,
  style,
  ...rest
}: TextInputProps & {
  label: string;
  hint?: string;
  error?: string | null;
  keyboardType?: KeyboardTypeOptions;
}) {
  const t = useTheme();
  return (
    <View style={{ gap: space.xs }}>
      <Txt variant="label">{label}</Txt>
      <TextInput
        accessibilityLabel={label}
        accessibilityHint={hint}
        placeholderTextColor={t.textMuted}
        keyboardType={keyboardType}
        style={[
          styles.input,
          {
            backgroundColor: t.surface,
            borderColor: error ? t.caution : t.border,
            color: t.text,
          },
          style,
        ]}
        {...rest}
      />
      {error ? (
        <Txt variant="caption" tone="caution" accessibilityLiveRegion="polite">
          {error}
        </Txt>
      ) : hint ? (
        <Txt variant="caption" tone="muted">
          {hint}
        </Txt>
      ) : null}
    </View>
  );
}

export function ToggleRow({
  title,
  description,
  value,
  onChange,
  disabled,
}: {
  title: string;
  description?: string;
  value: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  const t = useTheme();
  return (
    <View style={[styles.toggle, { backgroundColor: t.surface, borderColor: t.border }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{title}</Txt>
        {description ? (
          <Txt variant="caption" tone="muted">
            {description}
          </Txt>
        ) : null}
      </View>
      <Switch
        value={value}
        onValueChange={onChange}
        disabled={disabled}
        accessibilityLabel={title}
        accessibilityHint={description}
        trackColor={{ true: t.primary, false: t.border }}
      />
    </View>
  );
}

/** Tappable settings/navigation row. */
export function LinkRow({
  emoji,
  title,
  value,
  onPress,
  hint,
}: {
  emoji?: string;
  title: string;
  value?: string;
  onPress: () => void;
  hint?: string;
}) {
  const t = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={value ? `${title}: ${value}` : title}
      accessibilityHint={hint}
      onPress={onPress}
      style={({ pressed }) => [
        styles.link,
        { backgroundColor: pressed ? t.surfaceAlt : t.surface, borderColor: t.border },
      ]}>
      {emoji ? (
        <Text style={{ fontSize: 22 }} accessible={false}>
          {emoji}
        </Text>
      ) : null}
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="label">{title}</Txt>
        {value ? (
          <Txt variant="caption" tone="muted" numberOfLines={2}>
            {value}
          </Txt>
        ) : null}
      </View>
      <Text style={{ color: t.textMuted, fontSize: 22 }} accessible={false}>
        ›
      </Text>
    </Pressable>
  );
}

/** Bottom sheet built on Modal; no slide animation when reduce motion is on. */
export function Sheet({
  visible,
  onClose,
  title,
  children,
}: {
  visible: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}) {
  const t = useTheme();
  const reduce = useReduceMotion();
  const { t: tr } = useTranslation();
  return (
    <Modal
      visible={visible}
      transparent
      animationType={reduce ? 'none' : 'slide'}
      onRequestClose={onClose}
      accessibilityViewIsModal>
      <Pressable
        style={styles.scrim}
        onPress={onClose}
        accessibilityRole="button"
        accessibilityLabel={tr('common.close')}
      />
      <SafeAreaView
        edges={['bottom']}
        style={[styles.sheet, { backgroundColor: t.bg, borderColor: t.border }]}>
        <Txt variant="heading" accessibilityRole="header" style={{ marginBottom: space.md }}>
          {title}
        </Txt>
        <ScrollView
          style={{ maxHeight: 520 }}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={{ gap: space.sm }}>
          {children}
        </ScrollView>
        <Button
          variant="ghost"
          label={tr('common.cancel')}
          onPress={onClose}
          style={{ marginTop: space.sm }}
        />
      </SafeAreaView>
    </Modal>
  );
}

export type SnackbarState = { message: string; actionLabel?: string; onAction?: () => void } | null;

/**
 * Snackbar with an optional action (Undo). Announced to screen readers; stays longer when a
 * screen reader is running so the action is reachable.
 */
export function Snackbar({ state, onDismiss }: { state: SnackbarState; onDismiss: () => void }) {
  const t = useTheme();
  const { t: tr } = useTranslation();
  useEffect(() => {
    if (!state) return;
    AccessibilityInfo.announceForAccessibility(state.message);
    let timer: ReturnType<typeof setTimeout> | undefined;
    AccessibilityInfo.isScreenReaderEnabled().then((sr) => {
      timer = setTimeout(onDismiss, sr ? 15_000 : 6_000);
    });
    return () => {
      if (timer) clearTimeout(timer);
    };
  }, [state, onDismiss]);
  if (!state) return null;
  return (
    <View
      style={[styles.snack, { backgroundColor: t.text }]}
      accessibilityLiveRegion="polite"
      pointerEvents="box-none">
      <Text style={{ color: t.bg, flex: 1, fontSize: 15 }}>{state.message}</Text>
      {state.onAction && state.actionLabel ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={state.actionLabel}
          onPress={() => {
            state.onAction?.();
            onDismiss();
          }}
          hitSlop={8}
          style={styles.snackAction}>
          <Text style={{ color: t.primarySoft, fontWeight: '800', fontSize: 15 }}>
            {state.actionLabel}
          </Text>
        </Pressable>
      ) : null}
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={tr('common.close')}
        onPress={onDismiss}
        hitSlop={8}
        style={styles.snackAction}>
        <Text style={{ color: t.bg, fontSize: 18 }}>×</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    flexDirection: 'row',
    gap: space.sm,
    alignItems: 'center',
    padding: space.md,
    borderRadius: radius.md,
  },
  input: {
    minHeight: TOUCH + 4,
    borderRadius: radius.md,
    borderWidth: 1,
    paddingHorizontal: space.lg,
    fontSize: 17,
  },
  toggle: {
    minHeight: 64,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md + 2,
    borderRadius: radius.md,
    borderWidth: 1,
  },
  link: {
    minHeight: 60,
    borderRadius: radius.md,
    borderWidth: 1,
    padding: space.md + 2,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
  },
  scrim: { flex: 1, backgroundColor: 'rgba(0,0,0,0.35)' },
  sheet: {
    padding: space.lg,
    borderTopLeftRadius: radius.lg,
    borderTopRightRadius: radius.lg,
    borderWidth: StyleSheet.hairlineWidth,
  },
  snack: {
    position: 'absolute',
    left: space.lg,
    right: space.lg,
    bottom: space.xl,
    minHeight: TOUCH + 8,
    borderRadius: radius.md,
    paddingLeft: space.lg,
    paddingRight: space.sm,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
  },
  snackAction: {
    minWidth: TOUCH,
    minHeight: TOUCH,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
