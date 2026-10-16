import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useChatAvailable, useConversations, useMyUserId } from '@/data/chat';
import { ConversationRow } from '@/features/chat-parts';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Screen } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Chat inbox (E18). Hidden entirely unless `chat.enabled` (D-230). Polled while focused and
 * refreshed on app foreground (D-231); a visible Refresh button mirrors pull-to-refresh.
 */
export default function ChatInboxScreen() {
  const { t } = useTranslation();
  const available = useChatAvailable();
  const conversations = useConversations();
  const myId = useMyUserId();

  if (!available) {
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji="💬"
          title={t('chat.unavailableTitle')}
          body={t('chat.unavailableBody')}
        />
      </Screen>
    );
  }

  const list = conversations.data ?? [];

  return (
    <Screen
      edges={[]}
      refreshing={conversations.isRefetching}
      onRefresh={() => void conversations.refetch()}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        <Button
          icon="✏️"
          label={t('chat.newMessage')}
          onPress={() => router.push({ pathname: '/chat/new', params: { kind: 'direct' } })}
        />
        <Button
          variant="secondary"
          icon="👥"
          label={t('chat.newGroup')}
          onPress={() => router.push({ pathname: '/chat/new', params: { kind: 'group' } })}
        />
      </View>
      <View style={{ marginVertical: space.md }}>
        <Banner icon="🔒">{t('chat.privacyNote')}</Banner>
      </View>

      {conversations.isPending ? (
        <SkeletonList count={3} height={80} />
      ) : conversations.isError ? (
        <ErrorState onRetry={() => void conversations.refetch()} />
      ) : list.length === 0 ? (
        <EmptyState emoji="💬" title={t('chat.emptyTitle')} body={t('chat.emptyBody')} />
      ) : (
        <View style={{ gap: space.sm }}>
          {list.map((c) => (
            <ConversationRow key={c.id} c={c} myId={myId} />
          ))}
        </View>
      )}

      <Button
        variant="ghost"
        label={conversations.isRefetching ? t('common.loading') : t('chat.refresh')}
        disabled={conversations.isRefetching}
        onPress={() => void conversations.refetch()}
        style={{ marginTop: space.md }}
      />
    </Screen>
  );
}
