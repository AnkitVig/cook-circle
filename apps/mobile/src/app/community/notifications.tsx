import type { NotificationOut, SocialPref } from 'api-client';
import { router } from 'expo-router';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, StyleSheet, View } from 'react-native';

import { useInbox, useMarkRead, useSocialPrefs, useUpdateSocialPrefs } from '@/data/community';
import { Avatar } from '@/features/avatar';
import { mergePages, notificationText, parseObjectRef } from '@/features/community-model';
import { ErrorState, SkeletonList, ToggleRow } from '@/ui/kit';
import { Button, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { radius, space, useTheme } from '@/ui/theme';

const PREF_KINDS: SocialPref['kind'][] = [
  'reaction',
  'comment',
  'reply',
  'follow',
  'follow_request',
  'tag',
];

/**
 * Notification inbox (E15-T02). Rows are grouped by the server ("Maya and 4 others reacted");
 * text is localized here from kind + names. Push text never includes nutrition (D-172).
 */
export default function NotificationsScreen() {
  const { t } = useTranslation();
  const inbox = useInbox();
  const markRead = useMarkRead();
  const prefs = useSocialPrefs();
  const updatePrefs = useUpdateSocialPrefs();
  const items = useMemo(() => mergePages(inbox.data?.pages ?? []), [inbox.data]);
  const unread = inbox.data?.pages[0]?.unread_count ?? 0;

  const open = (n: NotificationOut) => {
    if (!n.read) markRead.mutate({ ids: [n.id] });
    const ref = parseObjectRef(n.object_ref);
    if (!ref) return;
    if (ref.type === 'post')
      router.push({ pathname: '/community/post/[id]', params: { id: ref.id } });
    else if (n.kind === 'follow_request') router.push('/community/requests');
    else if (n.kind === 'follow' && n.actors[0])
      router.push({
        pathname: '/community/profile/[handle]',
        params: { handle: n.actors[0].handle },
      });
    else if (n.kind === 'system' || ref.type === 'appeal') router.push('/community/moderation');
  };

  const enabled = (kind: SocialPref['kind'], channel: SocialPref['channel']) =>
    (prefs.data ?? []).find((p) => p.kind === kind && p.channel === channel)?.enabled ?? true;

  const setPref = (kind: SocialPref['kind'], channel: SocialPref['channel'], value: boolean) =>
    updatePrefs.mutate({ prefs: [{ kind, channel, enabled: value }] });

  return (
    <Screen edges={[]} refreshing={inbox.isRefetching} onRefresh={() => void inbox.refetch()}>
      {unread > 0 ? (
        <Button
          variant="secondary"
          label={t('notifications.markAllRead', { count: unread })}
          disabled={markRead.isPending}
          onPress={() => markRead.mutate({ ids: null })}
          style={{ marginBottom: space.md }}
        />
      ) : null}

      {inbox.isPending ? (
        <SkeletonList count={3} height={60} />
      ) : inbox.isError ? (
        <ErrorState onRetry={() => void inbox.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          emoji="🔔"
          title={t('notifications.emptyTitle')}
          body={t('notifications.emptyBody')}
        />
      ) : (
        <View style={{ gap: space.sm }}>
          {items.map((n) => (
            <Row key={n.id} n={n} onPress={() => open(n)} />
          ))}
          {inbox.hasNextPage ? (
            <Button
              variant="ghost"
              label={t('community.loadMore')}
              disabled={inbox.isFetchingNextPage}
              onPress={() => void inbox.fetchNextPage()}
            />
          ) : null}
        </View>
      )}

      <SectionTitle hint={t('notifications.prefsHint')}>
        {t('notifications.prefsTitle')}
      </SectionTitle>
      {prefs.isError ? (
        <ErrorState onRetry={() => void prefs.refetch()} />
      ) : (
        <View style={{ gap: space.sm }}>
          {PREF_KINDS.map((k) => (
            <View key={k} style={{ gap: space.xs }}>
              <ToggleRow
                title={t(`notifications.pref_${k}`)}
                description={t('notifications.inApp')}
                value={enabled(k, 'in_app')}
                disabled={updatePrefs.isPending}
                onChange={(v) => setPref(k, 'in_app', v)}
              />
              <ToggleRow
                title={t(`notifications.pref_${k}`)}
                description={t('notifications.push')}
                value={enabled(k, 'push')}
                disabled={updatePrefs.isPending}
                onChange={(v) => setPref(k, 'push', v)}
              />
            </View>
          ))}
          <Txt variant="caption" tone="muted">
            {t('notifications.privacy')}
          </Txt>
        </View>
      )}
    </Screen>
  );
}

function Row({ n, onPress }: { n: NotificationOut; onPress: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const text = notificationText(n);
  const message = t(text.key, text.params);
  const when = new Date(n.updated_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
  });
  const lead = n.actors[0];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${n.read ? '' : `${t('notifications.unread')}, `}${message}, ${when}`}
      onPress={onPress}
      style={({ pressed }) => [
        styles.row,
        {
          backgroundColor: pressed ? theme.surfaceAlt : n.read ? theme.surface : theme.primarySoft,
          borderColor: theme.border,
        },
      ]}>
      {lead ? (
        <Avatar mediaId={lead.avatar_media_id} name={lead.display_name} size={36} />
      ) : (
        <Txt accessible={false}>🔔</Txt>
      )}
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant={n.read ? 'body' : 'label'}>{message}</Txt>
        <Txt variant="caption" tone="muted">
          {when}
        </Txt>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    minHeight: 60,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md,
    borderRadius: radius.md,
    borderWidth: 1,
  },
});
