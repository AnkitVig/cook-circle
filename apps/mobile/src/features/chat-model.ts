/**
 * Friend chat (E18) rules the screens share. Pure, unit tested.
 *
 * Privacy (D-191, D-195, D-232): nothing here logs, and message text is only ever passed
 * through to the screen that shows it. Signatures used for idempotency stay in memory.
 */
import type {
  ConversationIn,
  ConversationOut,
  MessageOut,
  MessageReportIn,
  Relationship,
} from 'api-client';

import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';

import { REPORT_CHOICES, type ApiReportReason } from './community-model';

/** Groups hold at most 10 people including you (D-071, D-192). */
export const MAX_GROUP = 10;
export const MAX_GROUP_OTHERS = MAX_GROUP - 1;
export const MAX_BODY = 2000;
export const MAX_TITLE = 60;
/** Own messages can be edited for 15 minutes (spec 018, `edit_window_closed`). */
export const EDIT_WINDOW_MS = 15 * 60_000;
/** Polling while a screen is focused, in place of Realtime for now (D-231). */
export const THREAD_POLL_MS = 5_000;
export const INBOX_POLL_MS = 15_000;
/** Chat variants come in 320, 640 and 1080; 320 always exists (media/imaging.py). */
export const ATTACHMENT_SIZE = 640;
export const ATTACHMENT_FALLBACK_SIZE = 320;

/**
 * Chat appears only when the server switch is on and the account is adult-attested (the same
 * client gate as community, D-200). Guest mode never has chat. Fails closed.
 */
export function chatAvailable(input: {
  mode: 'account' | 'guest' | 'undecided' | string;
  chatSwitch: boolean;
  adultAttested: boolean | null | undefined;
}): boolean {
  return input.mode === 'account' && input.chatSwitch && input.adultAttested === true;
}

// ---- Messages -------------------------------------------------------------------------------

/**
 * Pages arrive newest first (keyset on created_at, id). Polling refetches can shift items
 * across page boundaries, so merge without duplicates and keep newest first for an inverted
 * list.
 */
export function mergeMessages(pages: readonly { items: readonly MessageOut[] }[]): MessageOut[] {
  const seen = new Map<string, MessageOut>();
  for (const page of pages) {
    for (const m of page.items) if (!seen.has(m.id)) seen.set(m.id, m);
  }
  return [...seen.values()].sort((a, b) =>
    a.created_at === b.created_at
      ? b.id.localeCompare(a.id)
      : b.created_at.localeCompare(a.created_at),
  );
}

export type MessageView =
  { kind: 'placeholder' } | { kind: 'content'; body: string | null; photo: boolean };

/**
 * Deleted, removed or otherwise empty messages render as one neutral placeholder. Hidden
 * messages (urgent reports, blocks inside groups) are not returned by the API at all (D-213,
 * D-214); if one ever arrives without content it gets the same placeholder.
 */
export function messageView(
  m: Pick<MessageOut, 'deleted' | 'body' | 'has_attachment'>,
): MessageView {
  if (m.deleted || (!m.body && !m.has_attachment)) return { kind: 'placeholder' };
  return { kind: 'content', body: m.body, photo: m.has_attachment };
}

export function canEditMessage(
  m: Pick<MessageOut, 'is_mine' | 'deleted' | 'body' | 'created_at'>,
  canSend: boolean,
  now: number = Date.now(),
): boolean {
  if (!m.is_mine || m.deleted || !m.body || !canSend) return false;
  return now - Date.parse(m.created_at) < EDIT_WINDOW_MS;
}

export function canDeleteMessage(m: Pick<MessageOut, 'is_mine' | 'deleted'>): boolean {
  return m.is_mine && !m.deleted;
}

/** The API refuses reports on your own messages; a deleted message has nothing left to show. */
export function canReportMessage(m: Pick<MessageOut, 'is_mine' | 'deleted'>): boolean {
  return !m.is_mine && !m.deleted;
}

/**
 * Which message to mark as read: the newest one, once, and only if it isn't already the last
 * one marked. Returns null when nothing should be sent.
 */
export function markReadTarget(
  newest: Pick<MessageOut, 'id'> | undefined,
  lastMarked: string | null,
): string | null {
  if (!newest || newest.id === lastMarked) return null;
  return newest.id;
}

/** Body for `POST /messages/{id}/report`; reasons are the shared report choices (D-202). */
export function chatReportBody(
  choiceId: string,
  details: string,
): { reason: ApiReportReason; details: string | null } {
  const choice = REPORT_CHOICES.find((c) => c.id === choiceId);
  const trimmed = details.trim();
  return { reason: choice?.reason ?? 'other', details: trimmed ? trimmed.slice(0, 1000) : null };
}

/** What makes two send attempts "the same action" for the Idempotency-Key (D-158, D-194). */
export function sendSignature(conversationId: string, body: string | null, mediaId: string | null) {
  return signatureOf({ c: conversationId, b: body, m: mediaId });
}

export function trimBody(text: string): string | null {
  const t = text.trim();
  return t ? t.slice(0, MAX_BODY) : null;
}

// ---- Requests -------------------------------------------------------------------------------
// Create, send and report carry the screen-held key as the Idempotency-Key, so a retry after a
// timeout replays the stored result instead of sending twice (D-158, D-194, D-215).

export type SendVars = {
  conversationId: string;
  body: string | null;
  mediaId: string | null;
  key: string;
};

export function sendRequest(v: SendVars) {
  return {
    path: { conversation_id: v.conversationId },
    body: { body: v.body, media_id: v.mediaId },
    headers: { 'Idempotency-Key': v.key },
  };
}

export type CreateVars = { body: ConversationIn; key: string };

export function createRequest(v: CreateVars) {
  return { body: v.body, headers: { 'Idempotency-Key': v.key } };
}

export type ReportVars = { messageId: string; body: MessageReportIn; key: string };

export function reportRequest(v: ReportVars) {
  return {
    path: { message_id: v.messageId },
    body: v.body,
    headers: { 'Idempotency-Key': v.key },
  };
}

// ---- Conversations --------------------------------------------------------------------------

export function otherMembers(c: Pick<ConversationOut, 'members'>, myId: string | null) {
  return c.members.filter((m) => m.user_id !== myId);
}

/** Group title, else the other people's names; the screen localizes the empty case. */
export function conversationName(
  c: Pick<ConversationOut, 'kind' | 'title' | 'members'>,
  myId: string | null,
): string | null {
  if (c.kind === 'group' && c.title) return c.title;
  const names = otherMembers(c, myId)
    .filter((m) => m.active)
    .map((m) => m.display_name);
  if (names.length === 0) return null;
  return names.join(', ');
}

/** DMs need a mutual follow (or a shared household); groups need mutual follows (D-192). */
export function isMutualFollow(
  rel: Pick<Relationship, 'following' | 'follows_me' | 'blocked' | 'is_me'>,
): boolean {
  return rel.following && rel.follows_me && !rel.blocked && !rel.is_me;
}

export type Person = { userId: string; name: string; handle: string | null };

/** Adds or removes someone from a new group, keeping to 9 others (10 with you). */
export function toggleGroupMember(
  selected: readonly Person[],
  person: Person,
): { selected: Person[]; full: boolean } {
  if (selected.some((p) => p.userId === person.userId)) {
    return { selected: selected.filter((p) => p.userId !== person.userId), full: false };
  }
  if (selected.length >= MAX_GROUP_OTHERS) return { selected: [...selected], full: true };
  return { selected: [...selected, person], full: false };
}

export function conversationBody(
  kind: 'direct' | 'group',
  people: readonly Person[],
  title: string,
): ConversationIn | null {
  const ids = [...new Set(people.map((p) => p.userId))];
  if (kind === 'direct' && ids.length !== 1) return null;
  if (kind === 'group' && (ids.length < 1 || ids.length > MAX_GROUP_OTHERS)) return null;
  const t = title.trim().slice(0, MAX_TITLE);
  return { kind, member_ids: ids, title: kind === 'group' && t ? t : null };
}

// ---- Errors ---------------------------------------------------------------------------------

const KNOWN_ERRORS = [
  'not_eligible',
  'group_too_large',
  'conversation_closed',
  'edit_window_closed',
  'rate_limited',
  'invalid_media',
  'cannot_leave_direct',
  'cannot_report_own',
  'empty_message',
  'feature_disabled',
] as const;

/** i18n key for an API error from a chat action; never echoes server text. */
export function chatErrorKey(error: unknown): string {
  for (const code of KNOWN_ERRORS) if (isApiError(error, code)) return `chat.error_${code}`;
  return 'errors.actionFailed';
}

// ---- Photos ---------------------------------------------------------------------------------

/**
 * When a chat photo upload is finished. Chat photos are private, so they stop at `clean` and
 * never become `published`; the server still refuses one that had no real CSAM check (D-210).
 */
export function uploadState(
  purpose: 'avatar' | 'post' | 'recipe' | 'chat',
  scanState: string,
): 'done' | 'failed' | 'wait' {
  if (scanState === 'blocked' || scanState === 'failed') return 'failed';
  if (purpose === 'chat')
    return scanState === 'clean' || scanState === 'published' ? 'done' : 'wait';
  return scanState === 'published' ? 'done' : 'wait';
}

export function attachmentPath(messageId: string, size: number): string {
  return `/v1/chat/messages/${messageId}/attachment/${size}`;
}
