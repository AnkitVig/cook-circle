import { Redirect, router } from 'expo-router';
import { NativeTabs } from 'expo-router/unstable-native-tabs';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, View } from 'react-native';

import { useCommunityAvailable } from '@/data/community';
import { useSwitch } from '@/data/cycle2';
import { signOutEverywhere } from '@/data/providers';
import { useGate } from '@/features/gate';
import { isApiError } from '@/lib/api-error';
import { takePendingInvite } from '@/lib/pending-invite';
import { useSessionStore } from '@/store/session-store';
import { Button, Screen } from '@/ui/primitives';
import { ErrorState } from '@/ui/kit';
import { space, useTheme } from '@/ui/theme';

export default function TabsLayout() {
  const gate = useGate();
  const theme = useTheme();
  const { t } = useTranslation();
  const mode = useSessionStore((s) => s.mode);
  const ready = gate.kind === 'ready';
  const planning = useSwitch('planning.enabled');
  const community = useCommunityAvailable();
  // Android's bottom navigation allows at most five tabs: Community takes the Plan slot, and
  // the plan stays one tap away from Today and Kitchen (D-203).
  const showCommunity = mode === 'account' && community;
  const showPlan = mode === 'account' && planning && !showCommunity;

  // An invite opened while signed out resumes once sign-in and onboarding are done.
  useEffect(() => {
    if (!ready || mode !== 'account') return;
    void takePendingInvite()
      .then((token) => {
        if (token) router.push({ pathname: '/invite/[token]', params: { token } });
      })
      .catch(() => {});
  }, [ready, mode]);

  if (gate.kind === 'redirect') return <Redirect href={gate.href} />;
  if (gate.kind === 'loading') {
    return (
      <View
        style={{
          flex: 1,
          alignItems: 'center',
          justifyContent: 'center',
          backgroundColor: theme.bg,
        }}
        accessible
        accessibilityLabel={t('common.loading')}>
        <ActivityIndicator color={theme.primary} size="large" />
      </View>
    );
  }
  if (gate.kind === 'error') {
    const inactive = isApiError(gate.error, 'account_inactive');
    return (
      <Screen>
        <View style={{ gap: space.md, marginTop: space.xxl }}>
          <ErrorState
            title={inactive ? t('errors.inactiveTitle') : undefined}
            body={inactive ? t('errors.inactiveBody') : t('errors.startBody')}
            onRetry={inactive ? undefined : gate.retry}
          />
          <Button variant="ghost" label={t('settings.signOut')} onPress={signOutEverywhere} />
        </View>
      </Screen>
    );
  }

  return (
    <NativeTabs
      backgroundColor={theme.bg}
      indicatorColor={theme.primarySoft}
      labelStyle={{ selected: { color: theme.primary } }}
      tintColor={theme.primary}>
      <NativeTabs.Trigger name="index">
        <NativeTabs.Trigger.Label>{t('tabs.today')}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: 'fork.knife', selected: 'fork.knife' }}
          md="restaurant"
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="kitchen">
        <NativeTabs.Trigger.Label>{t('tabs.kitchen')}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: 'refrigerator', selected: 'refrigerator.fill' }}
          md="kitchen"
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="community" hidden={!showCommunity}>
        <NativeTabs.Trigger.Label>{t('tabs.community')}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: 'person.2', selected: 'person.2.fill' }}
          md="groups"
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="plan" hidden={!showPlan}>
        <NativeTabs.Trigger.Label>{t('tabs.plan')}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon
          sf={{ default: 'calendar', selected: 'calendar' }}
          md="calendar_month"
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="diary">
        <NativeTabs.Trigger.Label>{t('tabs.diary')}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: 'book', selected: 'book.fill' }} md="menu_book" />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="me">
        <NativeTabs.Trigger.Label>{t('tabs.me')}</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: 'person', selected: 'person.fill' }} md="person" />
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}
