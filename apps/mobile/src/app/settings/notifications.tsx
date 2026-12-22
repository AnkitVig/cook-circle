import type { NotificationPref } from 'api-client';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useNotificationPrefs, useUpdateNotificationPrefs } from '@/data/hooks';
import { Banner, ErrorState, LinkRow, SkeletonList, ToggleRow } from '@/ui/kit';
import { Screen, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

const KINDS: NotificationPref['kind'][] = ['cook_reminder', 'household', 'digest'];

/**
 * Notification choices (E07-T04). Everything is opt-in, and notifications never contain
 * nutrition values or diary content (constitution II).
 */
export default function NotificationsScreen() {
  const { t } = useTranslation();
  const prefs = useNotificationPrefs();
  const update = useUpdateNotificationPrefs();

  if (prefs.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} height={70} />
      </Screen>
    );
  }
  if (prefs.isError) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => void prefs.refetch()} />
      </Screen>
    );
  }

  const list = prefs.data ?? [];
  const enabled = (kind: NotificationPref['kind']) =>
    list.some((p) => p.kind === kind && p.channel === 'push' && p.enabled);

  const toggle = (kind: NotificationPref['kind'], value: boolean) => {
    const others = list.filter((p) => !(p.kind === kind && p.channel === 'push'));
    const existing = list.find((p) => p.kind === kind && p.channel === 'push');
    update.mutate({
      prefs: [...others, { ...(existing ?? { kind, channel: 'push' }), enabled: value }],
    });
  };

  return (
    <Screen edges={[]}>
      <Txt tone="muted" style={{ marginBottom: space.lg }}>
        {t('notifications.body')}
      </Txt>
      <View style={{ gap: space.sm }}>
        {KINDS.map((k) => (
          <ToggleRow
            key={k}
            title={t(`notifications.${k}`)}
            description={t(`notifications.${k}_desc`)}
            value={enabled(k)}
            disabled={update.isPending}
            onChange={(v) => toggle(k, v)}
          />
        ))}
      </View>
      {update.isError ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {t('errors.saveFailed')}
          </Banner>
        </View>
      ) : null}
      <Txt variant="caption" tone="muted" style={{ marginTop: space.lg }}>
        {t('notifications.privacy')}
      </Txt>
      <View style={{ marginTop: space.lg }}>
        <LinkRow
          emoji="⏰"
          title={t('reminders.title')}
          value={t('reminders.linkValue')}
          onPress={() => router.push('/settings/reminders')}
        />
      </View>
    </Screen>
  );
}
