import { useIsFocused } from 'expo-router';
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from '@tanstack/react-query';
import {
  createConversation,
  deleteMessage,
  editMessage,
  getConversation,
  getProfile,
  leaveConversation,
  listConversations,
  listMessages,
  markConversationRead,
  muteConversation,
  reportMessage,
  sendMessage,
} from 'api-client';
import { useEffect, useState } from 'react';

import {
  attachmentPath,
  chatAvailable,
  createRequest,
  INBOX_POLL_MS,
  reportRequest,
  sendRequest,
  THREAD_POLL_MS,
  type CreateVars,
  type ReportVars,
  type SendVars,
} from '@/features/chat-model';
import { unwrap } from '@/lib/api-error';
import { accountsAvailable, env } from '@/lib/env';
import { supabase } from '@/lib/supabase';

import { useSwitch } from './cycle2';
import { useAccountUserId, useMe, useMode } from './hooks';

/**
 * Friend chat data (E18). Everything sits under ['account', userId, 'chat', …] so sign-out
 * purges it with the rest of the account cache. The cache is memory-only; message text is
 * never logged, put in analytics or used to build notifications on the device (D-232).
 *
 * Delivery: polling while a chat screen is focused plus refetch on app foreground, instead
 * of a Supabase Realtime subscription for now (D-231).
 */
const k = (userId: string | null, ...rest: unknown[]) =>
  ['account', userId ?? 'none', 'chat', ...rest] as const;

export function useChatAvailable(): boolean {
  const mode = useMode();
  const chatSwitch = useSwitch('chat.enabled');
  const me = useMe();
  return chatAvailable({ mode, chatSwitch, adultAttested: me.data?.profile.adult_attested });
}

/** Photos only when the server says chat photos can be checked (D-210, D-230). */
export function useChatPhotosAvailable(): boolean {
  return useSwitch('chat.attachments.enabled');
}

/** My own user id as the chat API reports it (members carry user ids). */
export function useMyUserId(): string | null {
  const me = useMe();
  return me.data?.profile.id ?? null;
}

function useInvalidateChat() {
  const userId = useAccountUserId();
  const qc = useQueryClient();
  return (...parts: unknown[][]) =>
    Promise.all(
      (parts.length ? parts : [[]]).map((p) =>
        qc.invalidateQueries({ queryKey: k(userId, ...p) as unknown as QueryKey }),
      ),
    );
}

// ---- Queries --------------------------------------------------------------------------------

export function useConversations() {
  const userId = useAccountUserId();
  const available = useChatAvailable();
  const focused = useIsFocused();
  return useQuery({
    queryKey: k(userId, 'conversations'),
    queryFn: () => unwrap(listConversations({ query: { limit: 50 } })),
    enabled: !!userId && available,
    refetchInterval: focused ? INBOX_POLL_MS : false,
  });
}

/** Unread total for entry points; muted conversations don't count. */
export function useChatUnread(): number {
  const conversations = useConversations();
  return (conversations.data ?? []).reduce((n, c) => n + (c.muted ? 0 : c.unread), 0);
}

export function useConversation(id: string | undefined) {
  const userId = useAccountUserId();
  const available = useChatAvailable();
  const focused = useIsFocused();
  return useQuery({
    queryKey: k(userId, 'conversation', id),
    queryFn: () => unwrap(getConversation({ path: { conversation_id: id! } })),
    enabled: !!userId && !!id && available,
    refetchInterval: focused ? INBOX_POLL_MS : false,
  });
}

export function useMessages(id: string | undefined) {
  const userId = useAccountUserId();
  const available = useChatAvailable();
  const focused = useIsFocused();
  return useInfiniteQuery({
    queryKey: k(userId, 'conversation', id, 'messages'),
    queryFn: ({ pageParam }) =>
      unwrap(
        listMessages({
          path: { conversation_id: id! },
          query: { cursor: pageParam ?? null, limit: 30 },
        }),
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: !!userId && !!id && available,
    refetchInterval: focused ? THREAD_POLL_MS : false,
    // Keep only what's on screen: message text isn't kept around longer than needed.
    gcTime: 5 * 60_000,
  });
}

/** Profile lookup used to confirm a mutual follow before starting a chat. */
export function useChatProfile(handle: string | null) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: k(userId, 'profile', handle),
    queryFn: () => unwrap(getProfile({ path: { handle: handle! } })),
    enabled: !!userId && !!handle,
  });
}

// ---- Mutations ------------------------------------------------------------------------------

export function useCreateConversation() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: CreateVars) => unwrap(createConversation(createRequest(v))),
    onSettled: () => invalidate(['conversations']),
  });
}

export function useSendMessage() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: SendVars) => unwrap(sendMessage(sendRequest(v))),
    onSettled: (_d, _e, v) => invalidate(['conversation', v.conversationId], ['conversations']),
  });
}

export function useEditMessage() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: { conversationId: string; messageId: string; body: string }) =>
      unwrap(editMessage({ path: { message_id: v.messageId }, body: { body: v.body } })),
    onSettled: (_d, _e, v) => invalidate(['conversation', v.conversationId], ['conversations']),
  });
}

export function useDeleteMessage() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: { conversationId: string; messageId: string }) =>
      unwrap(deleteMessage({ path: { message_id: v.messageId } })),
    onSettled: (_d, _e, v) => invalidate(['conversation', v.conversationId], ['conversations']),
  });
}

export function useMarkConversationRead() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: { conversationId: string; messageId: string }) =>
      unwrap(
        markConversationRead({
          path: { conversation_id: v.conversationId },
          body: { message_id: v.messageId },
        }),
      ),
    onSuccess: () => invalidate(['conversations']),
  });
}

export function useMuteConversation() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: { conversationId: string; muted: boolean }) =>
      unwrap(
        muteConversation({ path: { conversation_id: v.conversationId }, body: { muted: v.muted } }),
      ),
    onSettled: (_d, _e, v) => invalidate(['conversation', v.conversationId], ['conversations']),
  });
}

export function useLeaveConversation() {
  const invalidate = useInvalidateChat();
  return useMutation({
    mutationFn: (v: { conversationId: string }) =>
      unwrap(leaveConversation({ path: { conversation_id: v.conversationId } })),
    onSettled: () => invalidate(),
  });
}

export function useReportChatMessage() {
  return useMutation({
    mutationFn: (v: ReportVars) => unwrap(reportMessage(reportRequest(v))),
  });
}

/** After a block or mute (social graph), conversations and messages may change for both sides. */
export function useRefreshChat() {
  return useInvalidateChat();
}

// ---- Attachments ----------------------------------------------------------------------------

/**
 * Source for a member-only attachment (D-199): the API URL plus the bearer token. Never a
 * public URL. The image is kept in memory only (`cachePolicy="memory"` at the call site).
 */
export function useAttachmentSource(messageId: string, size: number) {
  const [token, setToken] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    if (accountsAvailable) {
      void supabase.auth.getSession().then(({ data }) => {
        if (alive) setToken(data.session?.access_token ?? null);
      });
    }
    return () => {
      alive = false;
    };
  }, []);
  if (!token) return null;
  return {
    uri: `${env.apiUrl}${attachmentPath(messageId, size)}`,
    headers: { Authorization: `Bearer ${token}` },
  };
}
