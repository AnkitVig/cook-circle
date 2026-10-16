import { router, Stack, useIsFocused, useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ActivityIndicator,
  Alert,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  Text,
  TextInput,
  View,
} from 'react-native';
import type { MessageOut } from 'api-client';

import {
  useChatAvailable,
  useChatPhotosAvailable,
  useConversation,
  useDeleteMessage,
  useEditMessage,
  useMarkConversationRead,
  useMessages,
  useMyUserId,
  useSendMessage,
} from '@/data/chat';
import { uploadPhoto } from '@/data/community';
import {
  chatErrorKey,
  conversationName,
  markReadTarget,
  MAX_BODY,
  mergeMessages,
  sendSignature,
  trimBody,
} from '@/features/chat-model';
import { MessageBubble } from '@/features/chat-parts';
import { pickPhoto } from '@/features/photo-pick';
import { isApiError } from '@/lib/api-error';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Screen, Txt } from '@/ui/primitives';
import { radius, space, TOUCH, useTheme } from '@/ui/theme';

/**
 * One conversation (DM or group). Newest messages at the bottom; "Load earlier messages" is
 * a button, not only a scroll gesture. Every message has a ⋯ menu: report, mute and block for
 * other people's messages; edit and delete for your own (Apple 1.2, D-202, D-233).
 */
export default function ChatThreadScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const available = useChatAvailable();
  const photosAvailable = useChatPhotosAvailable();
  const focused = useIsFocused();
  const myId = useMyUserId();
  const conversation = useConversation(id);
  const messages = useMessages(id);
  const send = useSendMessage();
  const edit = useEditMessage();
  const del = useDeleteMessage();
  const markRead = useMarkConversationRead();
  const sendKey = useActionKey();

  const [draft, setDraft] = useState('');
  const [editing, setEditing] = useState<MessageOut | null>(null);
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  /** An uploaded photo whose send failed: retried with the same media id and key (D-158). */
  const [unsentPhoto, setUnsentPhoto] = useState<string | null>(null);

  const items = useMemo(() => mergeMessages(messages.data?.pages ?? []), [messages.data]);
  const c = conversation.data;
  const handles = useMemo(
    () => new Map((c?.members ?? []).map((m) => [m.user_id, m.handle])),
    [c?.members],
  );

  // Read marker: the newest message, once per change, only while this screen is in front.
  const lastMarked = useRef<string | null>(null);
  const baselined = useRef(false);
  const newest = items[0];
  useEffect(() => {
    if (!focused || !c || !newest || !id) return;
    if (!baselined.current) {
      baselined.current = true;
      if (c.unread === 0) {
        lastMarked.current = newest.id;
        return;
      }
    }
    const target = markReadTarget(newest, lastMarked.current);
    if (!target) return;
    lastMarked.current = target;
    markRead.mutate({ conversationId: id, messageId: target });
  }, [focused, c, newest, id, markRead]);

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
        <SkeletonList count={3} height={70} />
      </Screen>
    );
  }
  if (conversation.isError || !c || !id) {
    return (
      <Screen edges={[]}>
        {isApiError(conversation.error, 404) ? (
          <EmptyState emoji="🤔" title={t('chat.goneTitle')} body={t('chat.goneBody')}>
            <Button label={t('chat.backToInbox')} onPress={() => router.replace('/chat')} />
          </EmptyState>
        ) : (
          <ErrorState onRetry={() => void conversation.refetch()} />
        )}
      </Screen>
    );
  }

  const name = conversationName(c, myId) ?? t('chat.untitled');
  const busy = send.isPending || edit.isPending || uploading;

  const submit = async () => {
    const body = trimBody(draft);
    if (!body) return;
    setNotice(null);
    try {
      if (editing) {
        await edit.mutateAsync({ conversationId: id, messageId: editing.id, body });
        setEditing(null);
      } else {
        await send.mutateAsync({
          conversationId: id,
          body,
          mediaId: null,
          // Same text, same conversation, no success yet → same key, so a retry never
          // sends the message twice (D-158, D-194).
          key: sendKey.for(sendSignature(id, body, null)),
        });
        sendKey.succeeded();
      }
      setDraft('');
    } catch (e) {
      setNotice(t(chatErrorKey(e)));
    }
  };

  const sendPhotoMessage = async (mediaId: string) => {
    setNotice(null);
    try {
      await send.mutateAsync({
        conversationId: id,
        body: null,
        mediaId,
        // Same photo, no success yet → same key, so a retry never posts it twice.
        key: sendKey.for(sendSignature(id, null, mediaId)),
      });
      sendKey.succeeded();
      setUnsentPhoto(null);
    } catch (e) {
      setUnsentPhoto(mediaId);
      // `invalid_media` is what an unchecked photo gets (no CSAM provider, D-210).
      setNotice(
        isApiError(e, 'invalid_media') ? t('chat.photosUnavailableBody') : t(chatErrorKey(e)),
      );
    }
  };

  const sendPhoto = async () => {
    if (!photosAvailable) {
      Alert.alert(t('chat.photosUnavailableTitle'), t('chat.photosUnavailableBody'));
      return;
    }
    const picked = await pickPhoto('library');
    if (!picked.ok) {
      if (picked.reason === 'too_large') setNotice(t('chat.photoTooLarge'));
      return;
    }
    setNotice(null);
    setUnsentPhoto(null); // a newly picked photo replaces one that wasn't sent
    setUploading(true);
    let mediaId: string;
    try {
      mediaId = await uploadPhoto('chat', picked.photo.bytes, picked.photo.contentType);
    } catch (e) {
      const known = e instanceof Error && ['blocked', 'failed', 'timeout'].includes(e.message);
      setNotice(known ? t(`chat.photo_${(e as Error).message}`) : t(chatErrorKey(e)));
      return;
    } finally {
      setUploading(false);
    }
    await sendPhotoMessage(mediaId);
  };

  const confirmDelete = (m: MessageOut) =>
    Alert.alert(t('chat.deleteTitle'), t('chat.deleteBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('chat.delete'),
        style: 'destructive',
        onPress: () =>
          del.mutate(
            { conversationId: id, messageId: m.id },
            { onError: (e) => setNotice(t(chatErrorKey(e))) },
          ),
      },
    ]);

  const startEdit = (m: MessageOut) => {
    setEditing(m);
    setDraft(m.body ?? '');
  };

  return (
    <>
      <Stack.Screen
        options={{
          title: name,
          headerRight: () => (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={t('chat.detailsLabel', { name })}
              hitSlop={8}
              onPress={() => router.push({ pathname: '/chat/details/[id]', params: { id } })}
              style={{
                minWidth: TOUCH,
                height: TOUCH,
                alignItems: 'center',
                justifyContent: 'center',
              }}>
              <Text style={{ fontSize: 20 }}>ⓘ</Text>
            </Pressable>
          ),
        }}
      />
      <KeyboardAvoidingView
        style={{ flex: 1, backgroundColor: theme.bg }}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={Platform.OS === 'ios' ? 96 : 0}>
        {messages.isPending ? (
          <View style={{ padding: space.lg }}>
            <SkeletonList count={3} height={70} />
          </View>
        ) : messages.isError ? (
          <View style={{ padding: space.lg }}>
            <ErrorState onRetry={() => void messages.refetch()} />
          </View>
        ) : (
          <FlatList
            inverted
            data={items}
            keyExtractor={(m) => m.id}
            contentContainerStyle={{ padding: space.lg }}
            renderItem={({ item }) => (
              <MessageBubble
                m={item}
                showSender={c.kind === 'group'}
                senderHandle={item.sender_id ? (handles.get(item.sender_id) ?? null) : null}
                canSend={c.can_send}
                onEdit={startEdit}
                onDelete={confirmDelete}
              />
            )}
            ListEmptyComponent={
              <Txt tone="muted" style={{ textAlign: 'center', marginVertical: space.xl }}>
                {t('chat.noMessagesYet')}
              </Txt>
            }
            // Inverted: the footer renders at the top, above the oldest message.
            ListFooterComponent={
              messages.hasNextPage ? (
                <Button
                  variant="ghost"
                  label={messages.isFetchingNextPage ? t('common.loading') : t('chat.loadEarlier')}
                  disabled={messages.isFetchingNextPage}
                  onPress={() => void messages.fetchNextPage()}
                />
              ) : null
            }
          />
        )}

        <View
          style={{
            padding: space.md,
            paddingBottom: space.lg,
            gap: space.sm,
            borderTopWidth: 1,
            borderTopColor: theme.border,
            backgroundColor: theme.bg,
          }}>
          {notice ? (
            <Banner tone="caution" icon="⚠️">
              {notice}
            </Banner>
          ) : null}
          {!c.can_send ? (
            <Banner icon="🔒">{c.ended ? t('chat.endedBody') : t('chat.cannotSend')}</Banner>
          ) : (
            <>
              {editing ? (
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                  <Txt variant="caption" tone="muted" style={{ flex: 1 }}>
                    {t('chat.editing')}
                  </Txt>
                  <Button
                    variant="ghost"
                    label={t('common.cancel')}
                    accessibilityLabel={t('chat.cancelEdit')}
                    onPress={() => {
                      setEditing(null);
                      setDraft('');
                    }}
                  />
                </View>
              ) : null}
              <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: space.sm }}>
                {!editing ? (
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={
                      photosAvailable ? t('chat.addPhoto') : t('chat.photosUnavailableLabel')
                    }
                    accessibilityState={{ disabled: busy }}
                    disabled={busy}
                    onPress={() => void sendPhoto()}
                    style={{
                      width: TOUCH,
                      height: TOUCH,
                      alignItems: 'center',
                      justifyContent: 'center',
                      opacity: photosAvailable ? 1 : 0.5,
                    }}>
                    <Text style={{ fontSize: 22 }}>📷</Text>
                  </Pressable>
                ) : null}
                <TextInput
                  value={draft}
                  onChangeText={setDraft}
                  placeholder={t('chat.placeholderInput')}
                  placeholderTextColor={theme.textMuted}
                  accessibilityLabel={editing ? t('chat.editInput') : t('chat.input')}
                  multiline
                  maxLength={MAX_BODY}
                  style={{
                    flex: 1,
                    minHeight: TOUCH,
                    maxHeight: 140,
                    paddingHorizontal: space.md,
                    paddingVertical: space.sm,
                    borderRadius: radius.md,
                    borderWidth: 1,
                    borderColor: theme.border,
                    backgroundColor: theme.surface,
                    color: theme.text,
                    fontSize: 16,
                  }}
                />
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel={editing ? t('chat.saveEdit') : t('chat.send')}
                  accessibilityState={{ disabled: busy || !trimBody(draft) }}
                  disabled={busy || !trimBody(draft)}
                  onPress={() => void submit()}
                  style={{
                    minWidth: TOUCH,
                    height: TOUCH,
                    borderRadius: radius.md,
                    alignItems: 'center',
                    justifyContent: 'center',
                    paddingHorizontal: space.md,
                    backgroundColor: busy || !trimBody(draft) ? theme.neutralSoft : theme.primary,
                  }}>
                  {busy ? (
                    <ActivityIndicator color={theme.primary} />
                  ) : (
                    <Text
                      style={{
                        color: !trimBody(draft) ? theme.textMuted : theme.onPrimary,
                        fontWeight: '700',
                      }}>
                      {editing ? t('chat.save') : t('chat.send')}
                    </Text>
                  )}
                </Pressable>
              </View>
              {unsentPhoto && !busy ? (
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
                  <Txt variant="caption" tone="muted" style={{ flexBasis: '100%' }}>
                    {t('chat.photoNotSent')}
                  </Txt>
                  <Button
                    variant="secondary"
                    label={t('chat.retryPhoto')}
                    onPress={() => void sendPhotoMessage(unsentPhoto)}
                  />
                  <Button
                    variant="ghost"
                    label={t('chat.discardPhoto')}
                    onPress={() => setUnsentPhoto(null)}
                  />
                </View>
              ) : null}
              {uploading ? (
                <Txt variant="caption" tone="muted" accessibilityLiveRegion="polite">
                  {t('chat.photoChecking')}
                </Txt>
              ) : null}
            </>
          )}
        </View>
      </KeyboardAvoidingView>
    </>
  );
}
