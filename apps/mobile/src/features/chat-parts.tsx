import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, Pressable, View } from 'react-native';
import type { ConversationOut, MessageOut } from 'api-client';

import {
  useAttachmentSource,
  useChatAvailable,
  useChatUnread,
  useCreateConversation,
  useRefreshChat,
} from '@/data/chat';
import { useBlock, useMute } from '@/data/community';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { LinkRow } from '@/ui/kit';
import { Button, Txt } from '@/ui/primitives';
import { radius, space, TOUCH, useTheme } from '@/ui/theme';

import {
  ATTACHMENT_FALLBACK_SIZE,
  ATTACHMENT_SIZE,
  canDeleteMessage,
  canEditMessage,
  canReportMessage,
  chatErrorKey,
  conversationName,
  messageView,
} from './chat-model';
import { SafetyMenu } from './safety-menu';

const time = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

// ---- Entry points ---------------------------------------------------------------------------

/** "Messages" row for the You tab. Renders nothing unless chat is available (D-230). */
export function ChatEntryRow() {
  const { t } = useTranslation();
  const available = useChatAvailable();
  const unread = useChatUnread();
  if (!available) return null;
  return (
    <LinkRow
      emoji="💬"
      title={t('chat.title')}
      value={unread > 0 ? t('chat.unreadCount', { count: unread }) : undefined}
      onPress={() => router.push('/chat')}
    />
  );
}

/** "Message" on a profile: only for mutual follows when chat is on (D-071, D-192). */
export function MessageButton({ userId, mutual }: { userId: string; mutual: boolean }) {
  const { t } = useTranslation();
  const available = useChatAvailable();
  const create = useCreateConversation();
  const key = useActionKey();
  if (!available || !mutual) return null;
  const start = async () => {
    const body = { kind: 'direct' as const, member_ids: [userId], title: null };
    try {
      const c = await create.mutateAsync({ body, key: key.for(signatureOf(body)) });
      key.succeeded();
      router.push({ pathname: '/chat/[id]', params: { id: c.id } });
    } catch (e) {
      Alert.alert(t('errors.title'), t(chatErrorKey(e)));
    }
  };
  return (
    <Button
      variant="secondary"
      icon="💬"
      label={t('chat.message')}
      disabled={create.isPending}
      onPress={() => void start()}
    />
  );
}

// ---- Person safety (block / mute from chat) -------------------------------------------------

/** Block (with confirmation) and mute a person by handle, with chat wording (D-071). */
export function usePersonSafety() {
  const { t } = useTranslation();
  const blockM = useBlock();
  const muteM = useMute();
  const refresh = useRefreshChat();
  const fail = () => Alert.alert(t('errors.title'), t('errors.actionFailed'));
  return {
    pending: blockM.isPending || muteM.isPending,
    block: (handle: string) =>
      Alert.alert(t('safety.blockTitle', { handle }), t('chat.blockBody'), [
        { text: t('common.cancel'), style: 'cancel' },
        {
          text: t('safety.block'),
          style: 'destructive',
          onPress: () =>
            blockM.mutate(
              { handle, on: true },
              {
                onSuccess: () => {
                  void refresh();
                  Alert.alert(t('safety.blockedTitle'), t('safety.blockedBody'));
                },
                onError: fail,
              },
            ),
        },
      ]),
    mute: (handle: string) =>
      muteM.mutate(
        { handle, on: true },
        {
          onSuccess: () => Alert.alert(t('safety.mutedTitle'), t('chat.mutedUserBody', { handle })),
          onError: fail,
        },
      ),
  };
}

// ---- Inbox row ------------------------------------------------------------------------------

export function ConversationRow({ c, myId }: { c: ConversationOut; myId: string | null }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const name = conversationName(c, myId) ?? t('chat.untitled');
  const preview = c.last_message
    ? c.kind === 'group'
      ? `${c.last_message.sender_name}: ${c.last_message.preview}`
      : c.last_message.preview
    : t('chat.noMessagesYet');
  const status = [
    c.unread > 0 ? t('chat.unreadCount', { count: c.unread }) : null,
    c.muted ? t('chat.muted') : null,
    c.ended ? t('chat.ended') : null,
  ].filter(Boolean) as string[];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={[name, ...status, preview].join(', ')}
      accessibilityHint={t('chat.openHint')}
      onPress={() => router.push({ pathname: '/chat/[id]', params: { id: c.id } })}
      style={({ pressed }) => ({
        minHeight: TOUCH + 16,
        padding: space.md,
        borderRadius: radius.md,
        borderWidth: 1,
        borderColor: theme.border,
        backgroundColor: pressed ? theme.surfaceAlt : theme.surface,
        gap: 2,
      })}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
        <Txt variant="label" numberOfLines={1} style={{ flex: 1 }}>
          {`${c.kind === 'group' ? '👥 ' : ''}${name}`}
        </Txt>
        {c.muted ? <Txt accessible={false}>🔕</Txt> : null}
        {c.unread > 0 ? (
          <View
            accessible={false}
            style={{
              minWidth: 24,
              paddingHorizontal: 6,
              borderRadius: radius.pill,
              backgroundColor: c.muted ? theme.neutralSoft : theme.primary,
              alignItems: 'center',
            }}>
            <Txt variant="caption" tone={c.muted ? 'muted' : 'onPrimary'}>
              {String(c.unread)}
            </Txt>
          </View>
        ) : null}
      </View>
      <Txt variant="caption" tone="muted" numberOfLines={1}>
        {preview}
      </Txt>
      {c.ended ? (
        <Txt variant="caption" tone="muted">
          {t('chat.ended')}
        </Txt>
      ) : null}
    </Pressable>
  );
}

// ---- Messages -------------------------------------------------------------------------------

/** Member-only photo (D-199), memory-cached only, never a public URL. */
export function AttachmentImage({ messageId, label }: { messageId: string; label: string }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const [size, setSize] = useState(ATTACHMENT_SIZE);
  const [failed, setFailed] = useState(false);
  const source = useAttachmentSource(messageId, size);
  if (failed || !source) {
    return (
      <View
        accessible
        accessibilityLabel={failed ? t('chat.photoUnavailable') : t('common.loading')}
        style={{
          width: 200,
          height: 140,
          borderRadius: radius.sm,
          backgroundColor: theme.neutralSoft,
          alignItems: 'center',
          justifyContent: 'center',
          padding: space.sm,
        }}>
        <Txt variant="caption" tone="muted" style={{ textAlign: 'center' }}>
          {failed ? t('chat.photoUnavailable') : '🖼️'}
        </Txt>
      </View>
    );
  }
  return (
    <Image
      source={source}
      cachePolicy="memory"
      accessibilityLabel={label}
      accessible
      contentFit="cover"
      style={{ width: 220, height: 220, borderRadius: radius.sm }}
      onError={() => {
        if (size !== ATTACHMENT_FALLBACK_SIZE) setSize(ATTACHMENT_FALLBACK_SIZE);
        else setFailed(true);
      }}
    />
  );
}

export function MessageBubble({
  m,
  showSender,
  senderHandle,
  canSend,
  onEdit,
  onDelete,
}: {
  m: MessageOut;
  showSender: boolean;
  senderHandle: string | null;
  canSend: boolean;
  onEdit: (m: MessageOut) => void;
  onDelete: (m: MessageOut) => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const view = messageView(m);
  const who = m.is_mine ? t('chat.you') : m.sender_name;
  const when = time(m.created_at);
  const edited = m.edited_at && view.kind === 'content' ? t('chat.edited') : null;
  const spoken =
    view.kind === 'placeholder'
      ? `${who}, ${when}: ${t('chat.placeholder')}`
      : [
          `${who}, ${when}`,
          view.body,
          view.photo ? t('chat.photoFrom', { name: who }) : null,
          edited,
        ]
          .filter(Boolean)
          .join(': ');

  const extra = [
    ...(canEditMessage(m, canSend) ? [{ label: t('chat.edit'), onPress: () => onEdit(m) }] : []),
    ...(canDeleteMessage(m)
      ? [{ label: t('chat.delete'), destructive: true, onPress: () => onDelete(m) }]
      : []),
  ];
  const menu =
    m.is_mine && extra.length === 0 ? null : (
      <SafetyMenu
        target="message"
        targetId={m.id}
        handle={m.is_mine ? null : senderHandle}
        report={canReportMessage(m)}
        label={t('chat.messageFrom', { name: who })}
        extra={extra}
      />
    );

  return (
    <View
      style={{
        flexDirection: m.is_mine ? 'row-reverse' : 'row',
        alignItems: 'flex-end',
        gap: space.xs,
        marginVertical: space.xs,
      }}>
      <View
        accessible
        accessibilityLabel={spoken}
        style={{
          maxWidth: '78%',
          padding: space.md,
          borderRadius: radius.lg,
          backgroundColor:
            view.kind === 'placeholder'
              ? theme.neutralSoft
              : m.is_mine
                ? theme.primarySoft
                : theme.surface,
          borderWidth: m.is_mine ? 0 : 1,
          borderColor: theme.border,
          gap: space.xs,
        }}>
        {showSender && !m.is_mine ? (
          <Txt variant="caption" tone="primary">
            {m.sender_name}
          </Txt>
        ) : null}
        {view.kind === 'placeholder' ? (
          <Txt tone="muted" style={{ fontStyle: 'italic' }}>
            {t('chat.placeholder')}
          </Txt>
        ) : (
          <>
            {view.photo ? (
              <AttachmentImage messageId={m.id} label={t('chat.photoFrom', { name: who })} />
            ) : null}
            {/* Links stay plain text until URL scanning exists (D-071). */}
            {view.body ? <Txt selectable>{view.body}</Txt> : null}
          </>
        )}
        <Txt variant="caption" tone="muted">
          {edited ? `${when} · ${edited}` : when}
        </Txt>
      </View>
      {menu}
    </View>
  );
}
