import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useDietaryNotes, useGathering, useGatheringActions } from '@/data/social-circle';
import { PeoplePicker, type Picked } from '@/features/people-picker';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Host view of guests (spec 020 FR-014/FR-014a/FR-016): approve people who came by link, see
 * who's going or waiting, read private dietary notes, and invite more friends.
 */
export default function GuestsScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const g = useGathering(id);
  const notes = useDietaryNotes(id, !!g.data?.is_host);
  const actions = useGatheringActions(id);
  const inviteKey = useActionKey();
  const [people, setPeople] = useState<Picked[]>([]);
  const [message, setMessage] = useState<{ tone: 'success' | 'caution'; text: string } | null>(
    null,
  );

  if (g.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={3} />
      </Screen>
    );
  }
  if (g.isError || !g.data) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => g.refetch()} />
      </Screen>
    );
  }
  const d = g.data;
  if (!d.is_host) {
    return (
      <Screen edges={[]}>
        <EmptyState
          emoji="🔒"
          title={t('gatherings.hostOnly')}
          body={t('gatherings.hostOnlyBody')}
        />
      </Screen>
    );
  }

  const by = (status: string) => d.guests.filter((x) => x.status === status);
  const pending = by('pending');
  const going = by('accepted');
  const waiting = by('waitlisted');
  const others = d.guests.filter((x) => x.status === 'none');

  const invite = async () => {
    const userIds = people.map((p) => p.userId);
    try {
      await actions.invite.mutateAsync({ userIds, key: inviteKey.for(signatureOf(userIds)) });
      inviteKey.succeeded();
      setPeople([]);
      setMessage({ tone: 'success', text: t('circles.invited', { count: userIds.length }) });
    } catch (e) {
      setMessage({
        tone: 'caution',
        text: isApiError(e, 'not_a_friend')
          ? t('share.mustFollowYouGeneric')
          : t('errors.saveFailed'),
      });
    }
  };

  const row = (x: (typeof d.guests)[number], extra?: React.ReactNode) => (
    <Card key={x.user_id} style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
      <View style={{ flex: 1 }}>
        <Txt variant="label">{x.author.display_name}</Txt>
        <Txt variant="caption" tone="muted">
          {`@${x.author.handle} · ${t(`gatherings.rsvp_${x.rsvp}`)}`}
        </Txt>
      </View>
      {extra}
    </Card>
  );

  const removeBtn = (x: (typeof d.guests)[number]) => (
    <Button
      variant="ghost"
      label={t('common.remove')}
      accessibilityLabel={t('gatherings.removeGuest', { name: x.author.display_name })}
      onPress={() => actions.remove.mutate(x.user_id)}
    />
  );

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      {message ? (
        <Banner tone={message.tone} icon={message.tone === 'success' ? '✅' : '⚠️'}>
          {message.text}
        </Banner>
      ) : null}

      {pending.length > 0 ? (
        <>
          <SectionTitle hint={t('gatherings.requestsHint')}>
            {t('gatherings.requests', { count: pending.length })}
          </SectionTitle>
          {pending.map((x) =>
            row(
              x,
              <>
                <Button
                  label={t('gatherings.approve')}
                  accessibilityLabel={t('gatherings.approveName', { name: x.author.display_name })}
                  onPress={() => actions.approve.mutate(x.user_id)}
                />
                {removeBtn(x)}
              </>,
            ),
          )}
        </>
      ) : null}

      <SectionTitle>
        {t('gatherings.goingOf', { count: going.length, limit: d.guest_limit })}
      </SectionTitle>
      {going.length === 0 ? (
        <Txt tone="muted">{t('gatherings.noOneYet')}</Txt>
      ) : (
        going.map((x) => row(x, removeBtn(x)))
      )}

      {waiting.length > 0 ? (
        <>
          <SectionTitle hint={t('gatherings.waitlistHint')}>
            {t('gatherings.waitlistTitle')}
          </SectionTitle>
          {waiting.map((x) => row(x, removeBtn(x)))}
        </>
      ) : null}

      {others.length > 0 ? (
        <>
          <SectionTitle>{t('gatherings.invitedTitle')}</SectionTitle>
          {others.map((x) => row(x, removeBtn(x)))}
        </>
      ) : null}

      <SectionTitle hint={t('gatherings.notesHint')}>{t('gatherings.notesTitle')}</SectionTitle>
      {(notes.data ?? []).length === 0 ? (
        <Txt tone="muted">{t('gatherings.noNotes')}</Txt>
      ) : (
        (notes.data ?? []).map((n) => (
          <Card key={n.user_id} style={{ gap: 2 }}>
            <Txt variant="label">{n.author.display_name}</Txt>
            <Txt>{n.note}</Txt>
          </Card>
        ))
      )}

      <SectionTitle>{t('gatherings.inviteMore')}</SectionTitle>
      <PeoplePicker selected={people} onChange={setPeople} />
      <Button
        label={t('circles.sendInvites', { count: people.length })}
        disabled={people.length === 0 || actions.invite.isPending}
        onPress={invite}
      />
    </Screen>
  );
}
