import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useChatAvailable, useChatProfile, useCreateConversation, useMyUserId } from '@/data/chat';
import { useCommunityAvailable } from '@/data/community';
import { useMe } from '@/data/hooks';
import {
  chatErrorKey,
  conversationBody,
  isMutualFollow,
  MAX_GROUP,
  MAX_GROUP_OTHERS,
  MAX_TITLE,
  toggleGroupMember,
  type Person,
} from '@/features/chat-model';
import { HANDLE_RE, normalizeHandle } from '@/features/community-model';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { useDebounced } from '@/lib/use-debounced';
import { Banner, TextField } from '@/ui/kit';
import {
  Button,
  Card,
  EmptyState,
  Screen,
  Segmented,
  SectionTitle,
  Txt,
} from '@/ui/primitives';
import { space } from '@/ui/theme';

type Kind = 'direct' | 'group';

/**
 * Start a DM (mutual follows or your household) or a group (mutual follows only, at most 10
 * people including you). No message requests to strangers in v1 (D-071, D-192). People are
 * found by exact @handle and confirmed as mutual follows before they can be picked.
 */
export default function NewChatScreen() {
  const { t } = useTranslation();
  const params = useLocalSearchParams<{ kind?: string }>();
  const available = useChatAvailable();
  const community = useCommunityAvailable();
  const me = useMe();
  const myId = useMyUserId();
  const create = useCreateConversation();
  const key = useActionKey();

  const [kind, setKind] = useState<Kind>(params.kind === 'group' ? 'group' : 'direct');
  const [handleText, setHandleText] = useState('');
  const [selected, setSelected] = useState<Person[]>([]);
  const [title, setTitle] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [full, setFull] = useState(false);

  const handle = normalizeHandle(useDebounced(handleText, 400));
  const lookup = useChatProfile(community && HANDLE_RE.test(handle) ? handle : null);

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

  const household = (me.data?.household.members ?? []).filter(
    (m) => !m.is_me && m.user_id !== myId,
  );

  const start = async (people: Person[], k: Kind) => {
    const body = conversationBody(k, people, title);
    if (!body) return;
    setError(null);
    try {
      const c = await create.mutateAsync({ body, key: key.for(signatureOf(body)) });
      key.succeeded();
      router.replace({ pathname: '/chat/[id]', params: { id: c.id } });
    } catch (e) {
      setError(t(chatErrorKey(e)));
    }
  };

  const toggle = (p: Person) => {
    const next = toggleGroupMember(selected, p);
    setSelected(next.selected);
    setFull(next.full);
  };

  const found = lookup.data;
  const foundPerson: Person | null = found
    ? { userId: found.id, name: found.display_name, handle: found.handle }
    : null;
  const mutual = found ? isMutualFollow(found.relationship) : false;
  const picked = !!foundPerson && selected.some((p) => p.userId === foundPerson.userId);

  return (
    <Screen edges={[]}>
      <Segmented<Kind>
        value={kind}
        onChange={(v) => {
          setKind(v);
          setError(null);
        }}
        options={[
          { value: 'direct', label: t('chat.directTab') },
          { value: 'group', label: t('chat.groupTab') },
        ]}
      />
      <Txt variant="caption" tone="muted" style={{ marginTop: space.sm }}>
        {kind === 'direct' ? t('chat.whoCanDm') : t('chat.whoCanGroup', { max: MAX_GROUP })}
      </Txt>

      {error ? (
        <View style={{ marginTop: space.md }}>
          <Banner tone="caution" icon="⚠️">
            {error}
          </Banner>
        </View>
      ) : null}

      {kind === 'direct' && household.length > 0 ? (
        <>
          <SectionTitle>{t('chat.household')}</SectionTitle>
          <View style={{ gap: space.sm }}>
            {household.map((m) => {
              const name = m.display_name ?? t('chat.householdMember');
              return (
                <Button
                  key={m.user_id}
                  variant="secondary"
                  icon="🏡"
                  label={name}
                  accessibilityLabel={t('chat.messagePerson', { name })}
                  disabled={create.isPending}
                  onPress={() => void start([{ userId: m.user_id, name, handle: null }], 'direct')}
                />
              );
            })}
          </View>
        </>
      ) : null}

      {community ? (
        <>
          <SectionTitle>{t('chat.findPerson')}</SectionTitle>
          <TextField
            label={t('chat.handleLabel')}
            hint={t('chat.handleHint')}
            value={handleText}
            onChangeText={setHandleText}
            autoCapitalize="none"
            autoCorrect={false}
          />
          {HANDLE_RE.test(handle) ? (
            <Card style={{ gap: space.sm, marginTop: space.sm }}>
              {lookup.isPending ? (
                <Txt tone="muted">{t('common.loading')}</Txt>
              ) : lookup.isError || !found || !foundPerson ? (
                <Txt tone="muted">
                  {isApiError(lookup.error, 404) ? t('chat.noSuchPerson') : t('errors.body')}
                </Txt>
              ) : !mutual ? (
                <Txt tone="muted">{t('chat.notMutual', { name: found.display_name })}</Txt>
              ) : (
                <>
                  <Txt variant="label">{`${found.display_name} · @${found.handle}`}</Txt>
                  {kind === 'direct' ? (
                    <Button
                      icon="💬"
                      label={t('chat.messagePerson', { name: found.display_name })}
                      disabled={create.isPending}
                      onPress={() => void start([foundPerson], 'direct')}
                    />
                  ) : (
                    <Button
                      variant={picked ? 'ghost' : 'secondary'}
                      label={
                        picked
                          ? t('chat.removePerson', { name: found.display_name })
                          : t('chat.addPerson', { name: found.display_name })
                      }
                      onPress={() => toggle(foundPerson)}
                    />
                  )}
                </>
              )}
            </Card>
          ) : null}
        </>
      ) : household.length === 0 ? (
        <View style={{ marginTop: space.lg }}>
          <Banner icon="💬">{t('chat.noOneYet')}</Banner>
        </View>
      ) : null}

      {kind === 'group' ? (
        <>
          <SectionTitle
            hint={t('chat.groupCount', { count: selected.length, max: MAX_GROUP_OTHERS })}>
            {t('chat.groupMembers')}
          </SectionTitle>
          {selected.length === 0 ? (
            <Txt tone="muted">{t('chat.groupEmpty')}</Txt>
          ) : (
            <View style={{ gap: space.xs }}>
              {selected.map((p) => (
                <Button
                  key={p.userId}
                  variant="secondary"
                  icon="✕"
                  label={t('chat.removePerson', { name: p.name })}
                  onPress={() => toggle(p)}
                />
              ))}
            </View>
          )}
          {full ? (
            <View style={{ marginTop: space.sm }}>
              <Banner tone="caution" icon="👥">
                {t('chat.groupFull', { max: MAX_GROUP })}
              </Banner>
            </View>
          ) : null}
          <View style={{ marginTop: space.md }}>
            <TextField
              label={t('chat.groupTitle')}
              hint={t('chat.groupTitleHint')}
              value={title}
              onChangeText={setTitle}
              maxLength={MAX_TITLE}
            />
          </View>
          <Button
            label={t('chat.createGroup')}
            disabled={selected.length === 0 || create.isPending}
            onPress={() => void start(selected, 'group')}
            style={{ marginTop: space.md }}
          />
        </>
      ) : null}
    </Screen>
  );
}
