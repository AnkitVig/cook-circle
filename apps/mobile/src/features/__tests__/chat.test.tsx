import '@/i18n';

import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import type { ConversationOut, MessageOut } from 'api-client';
import { Alert } from 'react-native';

import enCA from '@/i18n/en-CA.json';
import frCA from '@/i18n/fr-CA.json';
import { ApiError } from '@/lib/api-error';
import { ActionKey } from '@/lib/idempotency';

import {
  canDeleteMessage,
  canEditMessage,
  canReportMessage,
  chatAvailable,
  chatErrorKey,
  chatReportBody,
  conversationBody,
  conversationName,
  createRequest,
  EDIT_WINDOW_MS,
  isMutualFollow,
  markReadTarget,
  MAX_GROUP_OTHERS,
  mergeMessages,
  messageView,
  reportRequest,
  sendRequest,
  sendSignature,
  toggleGroupMember,
  trimBody,
  uploadState,
  type Person,
} from '../chat-model';
import { switchOn } from '../switches';

// ---- Mocks for the rendered components (no network, no native modules) ----------------------

let mockKeyCounter = 0;
jest.mock('@/lib/api', () => ({ newKey: () => `key-${++mockKeyCounter}` }));

const mockChatState = { available: false, unread: 0 };
const mockReportChat = {
  mutateAsync: jest.fn<(v: unknown) => Promise<unknown>>(),
  isError: false,
  isPending: false,
};
const mockCreateConv = {
  mutateAsync: jest.fn<(v: unknown) => Promise<unknown>>(),
  isPending: false,
};
const mockRefreshChat = jest.fn();
jest.mock('@/data/chat', () => ({
  useChatAvailable: () => mockChatState.available,
  useChatUnread: () => mockChatState.unread,
  useReportChatMessage: () => mockReportChat,
  useCreateConversation: () => mockCreateConv,
  useRefreshChat: () => mockRefreshChat,
  useAttachmentSource: () => null,
}));

const mockBlock = { mutate: jest.fn(), isPending: false };
const mockMute = { mutate: jest.fn(), isPending: false };
const mockGenericReport = { mutateAsync: jest.fn(), isError: false, isPending: false };
jest.mock('@/data/community', () => ({
  useBlock: () => mockBlock,
  useMute: () => mockMute,
  useReport: () => mockGenericReport,
}));

jest.mock('expo-router', () => ({ router: { push: jest.fn(), replace: jest.fn() } }));

// Imported after the mocks are declared (jest hoists jest.mock calls).
// eslint-disable-next-line import/first
import { ChatEntryRow, MessageBubble, MessageButton } from '../chat-parts';
// eslint-disable-next-line import/first
import { SafetyMenu } from '../safety-menu';

const msg = (over: Partial<MessageOut> = {}): MessageOut => ({
  id: 'm1',
  conversation_id: 'c1',
  sender_id: 'u2',
  sender_name: 'Maya',
  body: 'Hi there',
  has_attachment: false,
  deleted: false,
  display: null,
  is_mine: false,
  created_at: '2026-10-16T12:00:00Z',
  edited_at: null,
  ...over,
});

beforeEach(() => {
  jest.clearAllMocks();
  mockChatState.available = false;
  mockChatState.unread = 0;
  mockReportChat.isError = false;
});

// ---- Switch gate ----------------------------------------------------------------------------

describe('chat switch gate (D-230)', () => {
  it('is off by default and when config is missing (fails closed)', () => {
    expect(switchOn(undefined, 'chat.enabled')).toBe(false);
    expect(switchOn(null, 'chat.enabled')).toBe(false);
    expect(switchOn({}, 'chat.enabled')).toBe(false);
    expect(switchOn({ 'chat.enabled': true }, 'chat.enabled')).toBe(true);
  });
  it('photos need their own switch and chat itself', () => {
    expect(switchOn({ 'chat.enabled': true }, 'chat.attachments.enabled')).toBe(false);
    expect(switchOn({ 'chat.attachments.enabled': true }, 'chat.attachments.enabled')).toBe(false);
    expect(
      switchOn(
        { 'chat.enabled': true, 'chat.attachments.enabled': true },
        'chat.attachments.enabled',
      ),
    ).toBe(true);
  });
  it('needs an adult-attested account; guests never get chat', () => {
    expect(chatAvailable({ mode: 'account', chatSwitch: true, adultAttested: true })).toBe(true);
    expect(chatAvailable({ mode: 'account', chatSwitch: false, adultAttested: true })).toBe(false);
    expect(chatAvailable({ mode: 'account', chatSwitch: true, adultAttested: false })).toBe(false);
    expect(chatAvailable({ mode: 'account', chatSwitch: true, adultAttested: undefined })).toBe(
      false,
    );
    expect(chatAvailable({ mode: 'guest', chatSwitch: true, adultAttested: true })).toBe(false);
  });
  it('shows no entry point at all while chat is off', async () => {
    await render(<ChatEntryRow />);
    expect(screen.queryByText('Messages')).toBeNull();
    await render(<MessageButton userId="u2" mutual />);
    expect(screen.queryByRole('button', { name: 'Message' })).toBeNull();
  });
  it('shows the Messages entry with unread count once chat is on', async () => {
    mockChatState.available = true;
    mockChatState.unread = 3;
    await render(<ChatEntryRow />);
    expect(screen.getByRole('button', { name: 'Messages: 3 unread' })).toBeTruthy();
  });
  it('offers "Message" on a profile only for mutual follows', async () => {
    mockChatState.available = true;
    await render(<MessageButton userId="u2" mutual={false} />);
    expect(screen.queryByRole('button', { name: 'Message' })).toBeNull();
    await render(<MessageButton userId="u2" mutual />);
    expect(screen.getByRole('button', { name: 'Message' })).toBeTruthy();
  });
  it('mutual follow means both directions and no block', () => {
    const rel = { following: true, follows_me: true, blocked: false, is_me: false };
    expect(isMutualFollow(rel)).toBe(true);
    expect(isMutualFollow({ ...rel, follows_me: false })).toBe(false);
    expect(isMutualFollow({ ...rel, following: false })).toBe(false);
    expect(isMutualFollow({ ...rel, blocked: true })).toBe(false);
    expect(isMutualFollow({ ...rel, is_me: true })).toBe(false);
  });
});

// ---- Report and block (Apple 1.2) -----------------------------------------------------------

describe('report a message (D-193, D-202)', () => {
  const openReport = async () => {
    await fireEvent.press(
      screen.getByRole('button', { name: 'More options for message from Maya' }),
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Report' }));
    await waitFor(() => expect(screen.getByRole('radio', { name: 'Child safety' })).toBeTruthy());
  };

  it('sends the chat report with the mapped reason and an Idempotency-Key', async () => {
    mockReportChat.mutateAsync.mockResolvedValue({ id: 'r1', status: 'received', message: '' });
    await render(
      <SafetyMenu target="message" targetId="m1" handle="maya" label="message from Maya" />,
    );
    await openReport();
    await fireEvent.press(screen.getByRole('radio', { name: 'Child safety' }));
    // Urgent reasons show crisis contacts.
    expect(screen.getByText(/call 911/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Send report' }));
    await waitFor(() => expect(mockReportChat.mutateAsync).toHaveBeenCalledTimes(1));
    const v = mockReportChat.mutateAsync.mock.calls[0][0] as {
      messageId: string;
      body: unknown;
      key: string;
    };
    expect(v.messageId).toBe('m1');
    expect(v.body).toEqual({ reason: 'csam', details: null });
    expect(v.key).toMatch(/^key-/);
    expect(mockGenericReport.mutateAsync).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText(/You can also block this person/)).toBeTruthy());
  });

  it('retries a failed report with the same key, and a new reason gets a new key', async () => {
    mockReportChat.mutateAsync
      .mockRejectedValueOnce(new ApiError(0, {}))
      .mockResolvedValueOnce({ id: 'r1', status: 'received', message: '' });
    await render(
      <SafetyMenu target="message" targetId="m1" handle="maya" label="message from Maya" />,
    );
    await openReport();
    await fireEvent.press(screen.getByRole('radio', { name: 'Spam or scam' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Send report' }));
    await waitFor(() => expect(mockReportChat.mutateAsync).toHaveBeenCalledTimes(1));
    await fireEvent.press(screen.getByRole('button', { name: 'Send report' }));
    await waitFor(() => expect(mockReportChat.mutateAsync).toHaveBeenCalledTimes(2));
    const [a, b] = mockReportChat.mutateAsync.mock.calls.map((c) => (c[0] as { key: string }).key);
    expect(a).toBe(b);
  });

  it('never offers Report on my own message, but offers edit and delete', async () => {
    const onEdit = jest.fn();
    const onDelete = jest.fn();
    await render(
      <MessageBubble
        m={msg({ is_mine: true, sender_id: 'me', created_at: new Date().toISOString() })}
        showSender={false}
        senderHandle={null}
        canSend
        onEdit={onEdit}
        onDelete={onDelete}
      />,
    );
    await fireEvent.press(
      screen.getByRole('button', { name: 'More options for message from You' }),
    );
    expect(screen.queryByRole('button', { name: 'Report' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Block/ })).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Edit message' }));
    expect(onEdit).toHaveBeenCalled();
  });

  it('renders deleted messages as a neutral placeholder without their text', async () => {
    await render(
      <MessageBubble
        m={msg({ deleted: true, body: null, display: 'Message deleted' })}
        showSender
        senderHandle="maya"
        canSend
        onEdit={jest.fn()}
        onDelete={jest.fn()}
      />,
    );
    expect(screen.getByText('Message no longer available')).toBeTruthy();
    expect(screen.queryByText('Hi there')).toBeNull();
    // Still possible to block or mute the sender from the message menu.
    await fireEvent.press(
      screen.getByRole('button', { name: 'More options for message from Maya' }),
    );
    expect(screen.queryByRole('button', { name: 'Report' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Block @maya' })).toBeTruthy();
  });
});

describe('block and mute from a message', () => {
  it('confirms, explains the DM ends for both, then blocks and refreshes chat', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => {});
    mockBlock.mutate.mockImplementation((...args: unknown[]) => {
      (args[1] as { onSuccess: () => void }).onSuccess();
    });
    await render(
      <SafetyMenu target="message" targetId="m1" handle="maya" label="message from Maya" />,
    );
    await fireEvent.press(
      screen.getByRole('button', { name: 'More options for message from Maya' }),
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Block @maya' }));
    expect(alert).toHaveBeenCalledTimes(1);
    const [title, body, buttons] = alert.mock.calls[0] as [
      string,
      string,
      { text: string; onPress?: () => void }[],
    ];
    expect(title).toBe('Block @maya?');
    expect(body).toMatch(/direct chat ends for both of you/);
    expect(mockBlock.mutate).not.toHaveBeenCalled(); // nothing happens before confirming
    await act(async () => buttons.find((b) => b.text === 'Block')!.onPress!());
    expect(mockBlock.mutate).toHaveBeenCalledWith(
      { handle: 'maya', on: true },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    );
    expect(mockRefreshChat).toHaveBeenCalled();
    alert.mockRestore();
  });

  it('mutes the sender by handle', async () => {
    await render(
      <SafetyMenu target="message" targetId="m1" handle="maya" label="message from Maya" />,
    );
    await fireEvent.press(
      screen.getByRole('button', { name: 'More options for message from Maya' }),
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Mute @maya' }));
    expect(mockMute.mutate).toHaveBeenCalledWith({ handle: 'maya', on: true }, expect.anything());
  });
});

// ---- Idempotency keys -----------------------------------------------------------------------

describe('chat idempotency keys (D-158, D-194, D-215)', () => {
  it('puts the screen-held key on create, send and report requests', () => {
    expect(
      sendRequest({ conversationId: 'c1', body: 'hi', mediaId: null, key: 'k1' }).headers,
    ).toEqual({ 'Idempotency-Key': 'k1' });
    expect(
      createRequest({ body: { kind: 'direct', member_ids: ['u2'], title: null }, key: 'k2' })
        .headers,
    ).toEqual({ 'Idempotency-Key': 'k2' });
    expect(
      reportRequest({ messageId: 'm1', body: { reason: 'spam', details: null }, key: 'k3' }),
    ).toEqual({
      path: { message_id: 'm1' },
      body: { reason: 'spam', details: null },
      headers: { 'Idempotency-Key': 'k3' },
    });
  });

  it('a retried send keeps its key; a sent message or new text gets a new one', () => {
    let n = 0;
    const key = new ActionKey(() => `k${++n}`);
    const first = key.for(sendSignature('c1', 'hello', null));
    expect(key.for(sendSignature('c1', 'hello', null))).toBe(first); // timeout → retry
    expect(key.for(sendSignature('c1', 'hello!', null))).not.toBe(first); // edited draft
    const second = key.for(sendSignature('c1', 'hello', null));
    key.succeeded();
    // Sending the same words again later is a new message, so a new key.
    expect(key.for(sendSignature('c1', 'hello', null))).not.toBe(second);
  });

  it('send signatures differ by conversation and photo', () => {
    expect(sendSignature('c1', 'hi', null)).not.toBe(sendSignature('c2', 'hi', null));
    expect(sendSignature('c1', null, 'p1')).not.toBe(sendSignature('c1', null, 'p2'));
  });
});

// ---- Model ----------------------------------------------------------------------------------

describe('messages', () => {
  it('merges polled pages newest first without duplicates', () => {
    const a = msg({ id: 'a', created_at: '2026-10-16T12:00:00Z' });
    const b = msg({ id: 'b', created_at: '2026-10-16T12:01:00Z' });
    const c = msg({ id: 'c', created_at: '2026-10-16T12:02:00Z' });
    expect(mergeMessages([{ items: [c, b] }, { items: [b, a] }]).map((m) => m.id)).toEqual([
      'c',
      'b',
      'a',
    ]);
  });
  it('placeholders for deleted or empty messages; content otherwise', () => {
    expect(messageView({ deleted: true, body: 'x', has_attachment: false }).kind).toBe(
      'placeholder',
    );
    expect(messageView({ deleted: false, body: null, has_attachment: false }).kind).toBe(
      'placeholder',
    );
    expect(messageView({ deleted: false, body: null, has_attachment: true })).toEqual({
      kind: 'content',
      body: null,
      photo: true,
    });
  });
  it('edit only my live text within 15 minutes and while I can send', () => {
    const now = Date.parse('2026-10-16T12:10:00Z');
    const mine = msg({ is_mine: true });
    expect(canEditMessage(mine, true, now)).toBe(true);
    expect(canEditMessage(mine, false, now)).toBe(false);
    expect(canEditMessage(msg(), true, now)).toBe(false);
    expect(canEditMessage(mine, true, Date.parse(mine.created_at) + EDIT_WINDOW_MS)).toBe(false);
    expect(canDeleteMessage(mine)).toBe(true);
    expect(canDeleteMessage({ ...mine, deleted: true })).toBe(false);
    expect(canReportMessage(mine)).toBe(false);
    expect(canReportMessage(msg())).toBe(true);
  });
  it('marks the newest message read once', () => {
    expect(markReadTarget(undefined, null)).toBeNull();
    expect(markReadTarget({ id: 'a' }, null)).toBe('a');
    expect(markReadTarget({ id: 'a' }, 'a')).toBeNull();
    expect(markReadTarget({ id: 'b' }, 'a')).toBe('b');
  });
  it('trims the draft and builds report bodies', () => {
    expect(trimBody('   ')).toBeNull();
    expect(trimBody(' hi ')).toBe('hi');
    expect(chatReportBody('child_safety', '  ')).toEqual({ reason: 'csam', details: null });
    expect(chatReportBody('nope', ' rude ')).toEqual({ reason: 'other', details: 'rude' });
  });
});

describe('conversations', () => {
  const conv = (over: Partial<ConversationOut>): ConversationOut => ({
    id: 'c1',
    kind: 'direct',
    title: null,
    members: [
      { user_id: 'me', display_name: 'Me', handle: 'me', role: 'owner', active: true },
      { user_id: 'u2', display_name: 'Maya', handle: 'maya', role: 'member', active: true },
      { user_id: 'u3', display_name: 'Sam', handle: null, role: 'member', active: false },
    ],
    last_message: null,
    unread: 0,
    muted: false,
    ended: false,
    can_send: true,
    created_at: '2026-10-16T12:00:00Z',
    ...over,
  });
  it('names a DM after the other active person and a group by its title', () => {
    expect(conversationName(conv({}), 'me')).toBe('Maya');
    expect(conversationName(conv({ kind: 'group', title: 'Soup club' }), 'me')).toBe('Soup club');
    expect(conversationName(conv({ members: [] }), 'me')).toBeNull();
  });
  it('caps a new group at 9 others (10 with me) and toggles people', () => {
    const people: Person[] = Array.from({ length: 10 }, (_, i) => ({
      userId: `u${i}`,
      name: `P${i}`,
      handle: `p${i}`,
    }));
    let sel: Person[] = [];
    for (const p of people.slice(0, MAX_GROUP_OTHERS)) sel = toggleGroupMember(sel, p).selected;
    expect(sel).toHaveLength(9);
    const over = toggleGroupMember(sel, people[9]);
    expect(over.full).toBe(true);
    expect(over.selected).toHaveLength(9);
    expect(toggleGroupMember(sel, people[0]).selected).toHaveLength(8);
  });
  it('builds conversation bodies only for valid shapes', () => {
    const p = (id: string): Person => ({ userId: id, name: id, handle: id });
    expect(conversationBody('direct', [p('a')], 'ignored')).toEqual({
      kind: 'direct',
      member_ids: ['a'],
      title: null,
    });
    expect(conversationBody('direct', [p('a'), p('b')], '')).toBeNull();
    expect(conversationBody('group', [], 'x')).toBeNull();
    expect(conversationBody('group', [p('a'), p('b')], '  Soup  ')).toEqual({
      kind: 'group',
      member_ids: ['a', 'b'],
      title: 'Soup',
    });
  });
});

describe('errors and photos', () => {
  it('maps API codes to localized messages, never server text', () => {
    expect(chatErrorKey(new ApiError(403, { code: 'not_eligible' }))).toBe(
      'chat.error_not_eligible',
    );
    expect(chatErrorKey(new ApiError(409, { code: 'edit_window_closed' }))).toBe(
      'chat.error_edit_window_closed',
    );
    expect(chatErrorKey(new Error('x'))).toBe('errors.actionFailed');
  });
  it('chat photos finish at clean (private); public photos only when published', () => {
    expect(uploadState('chat', 'clean')).toBe('done');
    expect(uploadState('chat', 'pending')).toBe('wait');
    expect(uploadState('chat', 'blocked')).toBe('failed');
    expect(uploadState('post', 'clean')).toBe('wait');
    expect(uploadState('post', 'published')).toBe('done');
  });
});

// ---- Copy and privacy -----------------------------------------------------------------------

describe('chat copy and privacy', () => {
  it('has every chat string in both en-CA and fr-CA', () => {
    const en = Object.keys(enCA.chat).sort();
    const fr = Object.keys(frCA.chat).sort();
    expect(fr).toEqual(en);
  });

  it('never logs from chat code (message text must stay out of logs)', () => {
    // Node built-ins are loaded at runtime only; the app's tsconfig has no Node types.
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const fs = require('fs') as {
      readdirSync: (d: string) => string[];
      readFileSync: (f: string, e: string) => string;
      statSync: (p: string) => { isDirectory: () => boolean };
    };
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const src = `${(require('path') as { resolve: (...p: string[]) => string }).resolve('src')}`;
    const files = [`${src}/data/chat.ts`, `${src}/features/chat-model.ts`, `${src}/features/chat-parts.tsx`, `${src}/features/safety-menu.tsx`];
    const walk = (dir: string) => {
      for (const f of fs.readdirSync(dir)) {
        const p = `${dir}/${f}`;
        if (fs.statSync(p).isDirectory()) walk(p);
        else files.push(p);
      }
    };
    walk(`${src}/app/chat`);
    expect(files.length).toBeGreaterThanOrEqual(8);
    for (const f of files) {
      expect(fs.readFileSync(f, 'utf8')).not.toMatch(/console\.|Sentry|captureMessage|track\(/);
    }
  });
});
