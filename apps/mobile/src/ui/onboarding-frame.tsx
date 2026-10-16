import { router } from 'expo-router';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, Text, View } from 'react-native';

import { Button, ProgressBar, Screen, Txt } from './primitives';
import { space, useTheme } from './theme';

export const ONBOARDING_STEPS = 4;

/**
 * Shared frame for onboarding steps. In edit mode (opened from the You tab) it hides
 * the progress bar and the primary action saves and goes back instead of continuing.
 */
export function OnboardingFrame({
  step,
  title,
  body,
  children,
  actionLabel,
  onAction,
  actionDisabled,
  secondary,
  edit,
}: {
  step: number;
  title: string;
  body?: string;
  children: ReactNode;
  actionLabel?: string;
  onAction: () => void;
  actionDisabled?: boolean;
  secondary?: ReactNode;
  edit?: boolean;
}) {
  const t = useTheme();
  const { t: tr } = useTranslation();
  return (
    <Screen
      edges={['top']}
      footer={
        <View style={{ gap: space.sm, paddingBottom: space.sm }}>
          <Button
            label={actionLabel ?? (edit ? tr('common.save') : tr('common.continue'))}
            onPress={onAction}
            disabled={actionDisabled}
          />
          {secondary}
        </View>
      }>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 }}>
        {router.canGoBack() ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={tr('common.back')}
            hitSlop={12}
            onPress={() => router.back()}
            style={{ width: 44, height: 44, justifyContent: 'center' }}>
            <Text style={{ fontSize: 26, color: t.primary }}>‹</Text>
          </Pressable>
        ) : null}
        {!edit ? (
          <View style={{ flex: 1 }}>
            <ProgressBar step={step} total={ONBOARDING_STEPS} />
          </View>
        ) : null}
      </View>
      <View style={{ marginTop: space.lg, marginBottom: space.md, gap: space.sm }}>
        <Txt variant="title" accessibilityRole="header">
          {title}
        </Txt>
        {body ? <Txt tone="muted">{body}</Txt> : null}
      </View>
      {children}
    </Screen>
  );
}
