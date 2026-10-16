import { router, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Alert, Linking, View } from 'react-native';

import {
  useChatAvailable,
  useConversation,
  useLeaveConversation,
  useMuteConversation,
  useMyUserId,
} from '@/data/chat';
import { useCommunityAvailable } from '@/data/community';
import { chatErrorKey, conversationName, otherMembers } from '@/features/chat-model';
import { usePersonSafety } from '@/features/chat-parts';
import { env } from '@/lib/env';
import { Banner, ErrorState, SkeletonList, ToggleRow } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Conversation details: who's in it, mute, leave (groups only), and block or mute each person
 * (Apple 1.2). A DM can't be left; blocking ends it for both people (D-071).
 */
export default function ChatDetailsScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const available = useChatAvailable();
  const community = useCommunityAvailable();
  const myId = useMyUserId();
  const conversation = useConversation(id);
  const muteM = useMuteConversation();
  const leaveM = useLeaveConversation();
  const safety = usePersonSafety();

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
  if (conversation.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} height={80} />
      </Screen>
    );
  }
  if (conversation.isError || !conversation.data || !id) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => void conversation.refetch()} />
      </Screen>
    );
  }

  const c = conversation.data;
  const others = otherMembers(c, myId);

  const confirmLeave = () =>
    Alert.alert(t('chat.leaveTitle'), t('chat.leaveBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('chat.leave'),
        style: 'destructive',
        onPress: () =>
          leaveM.mutate(
            { conversationId: id },
            {
              onSuccess: () => router.replace('/chat'),
              onError: (e) => Alert.alert(t('errors.title'), t(chatErrorKey(e))),
            },
          ),
      },
    ]);

  return (
    <Screen edges={[]}>
      <Txt variant="title" accessibilityRole="header">
        {conversationName(c, myId) ?? t('chat.untitled')}
      </Txt>
      <Txt tone="muted">
        {c.kind === 'group'
          ? t('chat.groupOf', { count: c.members.filter((m) => m.active).length })
          : t('chat.direct')}
      </Txt>

      {c.ended ? (
        <View style={{ marginTop: space.md }}>
          <Banner icon="🔒">{t('chat.endedBody')}</Banner>
        </View>
      ) : null}

      <View style={{ marginTop: space.lg }}>
        <ToggleRow
          title={t('chat.muteConversation')}
          description={t('chat.muteConversationHint')}
          value={c.muted}
          disabled={muteM.isPending}
          onChange={(muted) =>
            muteM.mutate(
              { conversationId: id, muted },
              { onError: (e) => Alert.alert(t('errors.title'), t(chatErrorKey(e))) },
            )
          }
        />
      </View>

      <SectionTitle>{t('chat.people')}</SectionTitle>
      <View style={{ gap: space.sm }}>
        {others.map((m) => (
          <Card key={m.user_id} style={{ gap: space.sm }}>
            <Txt variant="label">
              {m.display_name}
              {m.handle ? ` · @${m.handle}` : ''}
              {!m.active ? ` · ${t('chat.leftGroup')}` : ''}
            </Txt>
            {m.handle ? (
              <View style={{ gap: space.xs }}>
                {community ? (
                  <Button
                    variant="ghost"
                    label={t('chat.viewProfile')}
                    accessibilityLabel={t('chat.viewProfileOf', { name: m.display_name })}
                    onPress={() =>
                      router.push({
                        pathname: '/community/profile/[handle]',
                        params: { handle: m.handle! },
                      })
                    }
                  />
                ) : null}
                <Button
                  variant="secondary"
                  icon="🔇"
                  label={t('safety.mute', { handle: m.handle })}
                  disabled={safety.pending}
                  onPress={() => safety.mute(m.handle!)}
                />
                <Button
                  variant="danger"
                  icon="⛔"
                  label={t('safety.blockUser', { handle: m.handle })}
                  disabled={safety.pending}
                  onPress={() => safety.block(m.handle!)}
                />
              </View>
            ) : (
              <Txt variant="caption" tone="muted">
                {t('chat.noHandleSafety')}
              </Txt>
            )}
          </Card>
        ))}
      </View>

      <View style={{ gap: space.sm, marginTop: space.lg }}>
        {c.kind === 'group' ? (
          <Button
            variant="danger"
            label={t('chat.leaveGroup')}
            disabled={leaveM.isPending}
            onPress={confirmLeave}
          />
        ) : (
          <Txt variant="caption" tone="muted">
            {t('chat.dmCantLeave')}
          </Txt>
        )}
        <Txt variant="caption" tone="muted">
          {t('chat.reportHint')}
        </Txt>
        <Button
          variant="ghost"
          label={t('safety.contact')}
          accessibilityHint={t('safety.contactHint')}
          onPress={() => void Linking.openURL(env.supportUrl)}
        />
      </View>
    </Screen>
  );
}
