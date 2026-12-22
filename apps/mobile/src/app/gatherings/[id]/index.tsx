import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import { useGathering, useGatheringActions } from '@/data/social-circle';
import { canClaim, KIND_EMOJI, placesLeft, statusKey } from '@/features/gathering-model';
import { shareInvite } from '@/features/invite-share';
import { isApiError } from '@/lib/api-error';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, ErrorState, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, Pill, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

type Reply = 'going' | 'maybe' | 'declined';

/**
 * One gathering (spec 020 US3). Big Going / Maybe / Can't go buttons, who brings what, a private
 * dietary note for the host, and the event chat. The exact address appears only once you're
 * going (T58); the server decides that, this screen only explains it.
 */
export default function GatheringScreen() {
  const { t, i18n } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const g = useGathering(id);
  const actions = useGatheringActions(id);
  const claimKey = useActionKey();
  const linkKey = useActionKey();
  const cancelKey = useActionKey();
  const [draft, setNote] = useState<string | null>(null);
  const [message, setMessage] = useState<{ tone: 'success' | 'caution'; text: string } | null>(
    null,
  );

  const savedNote = g.data?.my_guest?.dietary_note ?? '';
  const note = draft ?? savedNote;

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
  const me = d.my_guest;
  const accepted = d.is_host || me?.status === 'accepted';
  const cancelled = d.status === 'cancelled';
  const status = t(statusKey(d.is_host, me?.status ?? null, me?.rsvp ?? null));
  const when = new Date(d.starts_at).toLocaleString(i18n.language, {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
  const iHaveSlot = d.slots.some((s) => s.claimed_by_me);
  const left = placesLeft(d.guest_limit, d.counts.accepted);

  const reply = async (r: Reply) => {
    setMessage(null);
    try {
      const out = await actions.rsvp.mutateAsync(r);
      const st = (out as { my_guest?: { status?: string } } | undefined)?.my_guest?.status;
      if (r === 'going' && st === 'waitlisted')
        setMessage({ tone: 'success', text: t('gatherings.addedToWaitlist') });
      else if (r === 'going' && st === 'pending')
        setMessage({ tone: 'success', text: t('gatherings.askedHost') });
    } catch (e) {
      setMessage({
        tone: 'caution',
        text: isApiError(e, 'gathering_cancelled')
          ? t('gatherings.cancelled')
          : t('errors.saveFailed'),
      });
    }
  };

  const claim = async (slotId: string) => {
    try {
      await actions.claim.mutateAsync({ slotId, key: claimKey.for(`claim:${slotId}`) });
      claimKey.succeeded();
    } catch (e) {
      setMessage({
        tone: 'caution',
        text:
          isApiError(e, 'slot_taken') || isApiError(e, 'already_claimed')
            ? t('gatherings.slotTaken')
            : t('errors.saveFailed'),
      });
    }
  };

  const shareLink = async () => {
    try {
      const out = await actions.link.mutateAsync({ key: linkKey.for(`glink:${id}`) });
      linkKey.succeeded();
      await shareInvite(t('gatherings.linkMessage', { title: d.title, when }), out.path);
    } catch {
      setMessage({ tone: 'caution', text: t('errors.saveFailed') });
    }
  };

  const cancel = () =>
    Alert.alert(t('gatherings.cancelTitle'), t('gatherings.cancelBody'), [
      { text: t('gatherings.keep'), style: 'cancel' },
      {
        text: t('gatherings.cancelAction'),
        style: 'destructive',
        onPress: async () => {
          await actions.cancel.mutateAsync({ key: cancelKey.for(`cancel:${id}`) });
          cancelKey.succeeded();
        },
      },
    ]);

  const saveNote = async () => {
    try {
      await actions.note.mutateAsync(note.trim() || null);
      setMessage({ tone: 'success', text: t('gatherings.noteSaved') });
    } catch {
      setMessage({ tone: 'caution', text: t('errors.saveFailed') });
    }
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Stack.Screen options={{ title: d.title }} />
      <Card style={{ gap: space.xs }}>
        <Txt variant="heading" accessibilityRole="header">
          {`${KIND_EMOJI[d.kind]} ${d.title}`}
        </Txt>
        <Txt>{when}</Txt>
        <Txt tone="muted">
          {t('gatherings.hostedBy', { name: d.host.display_name, place: d.neighbourhood })}
        </Txt>
        {d.circle ? (
          <Txt variant="caption" tone="muted">
            {t('share.inCircle', { name: d.circle.name })}
          </Txt>
        ) : null}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.xs }}>
          {cancelled ? (
            <Pill tone="caution" label={t('gatherings.cancelled')} />
          ) : (
            <Pill tone={accepted ? 'success' : 'neutral'} label={status} />
          )}
          <Pill
            tone="neutral"
            label={left > 0 ? t('gatherings.placesLeft', { count: left }) : t('gatherings.full')}
          />
          {d.counts.waitlisted > 0 ? (
            <Pill
              tone="neutral"
              label={t('gatherings.waitlisted', { count: d.counts.waitlisted })}
            />
          ) : null}
        </View>
      </Card>

      {message ? (
        <Banner tone={message.tone} icon={message.tone === 'success' ? '✅' : '⚠️'}>
          {message.text}
        </Banner>
      ) : null}
      {cancelled ? (
        <Banner tone="caution" icon="🚫">
          {t('gatherings.cancelledBody')}
        </Banner>
      ) : null}

      {d.details ? <Txt>{d.details}</Txt> : null}

      <Card style={{ gap: space.xs }}>
        <Txt variant="label">{`📍 ${t('gatherings.address')}`}</Txt>
        {d.address ? (
          <>
            <Txt selectable>{d.address}</Txt>
            <Txt variant="caption" tone="muted">
              {t('gatherings.addressPrivate')}
            </Txt>
          </>
        ) : (
          <Txt tone="muted">
            {me?.status === 'pending'
              ? t('gatherings.addressAfterApproval')
              : t('gatherings.addressWhenGoing')}
          </Txt>
        )}
      </Card>

      {!d.is_host && !cancelled ? (
        <>
          <SectionTitle>{t('gatherings.areYouComing')}</SectionTitle>
          <View style={{ flexDirection: 'row', gap: space.sm }}>
            {(['going', 'maybe', 'declined'] as const).map((r) => (
              <Button
                key={r}
                variant={me?.rsvp === r ? 'primary' : 'secondary'}
                label={t(`gatherings.reply_${r}`)}
                accessibilityLabel={
                  me?.rsvp === r
                    ? t('gatherings.replyChosen', { reply: t(`gatherings.reply_${r}`) })
                    : undefined
                }
                disabled={actions.rsvp.isPending}
                onPress={() => reply(r)}
                style={{ flex: 1 }}
              />
            ))}
          </View>
        </>
      ) : null}

      {d.conversation_id ? (
        <Button
          variant="secondary"
          icon="💬"
          label={t('gatherings.openChat')}
          onPress={() =>
            router.push({ pathname: '/chat/[id]', params: { id: d.conversation_id! } })
          }
        />
      ) : null}

      {d.slots.length > 0 ? (
        <>
          <SectionTitle hint={t('gatherings.oneDishEach')}>
            {t('gatherings.whoBrings')}
          </SectionTitle>
          {d.slots.map((s) => (
            <Card key={s.id} style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
              <View style={{ flex: 1 }}>
                <Txt variant="label">{`${t(`gatherings.course_${s.course}`)}: ${s.label}`}</Txt>
                <Txt variant="caption" tone="muted">
                  {s.claimed_by
                    ? s.claimed_by_me
                      ? t('gatherings.youreBringing')
                      : t('gatherings.bringing', { name: s.claimed_by.display_name })
                    : t('gatherings.open')}
                </Txt>
              </View>
              {!cancelled && s.claimed_by_me ? (
                <Button
                  variant="ghost"
                  label={t('gatherings.unclaim')}
                  onPress={() => actions.unclaim.mutate(s.id)}
                />
              ) : !cancelled && canClaim(s, me?.status === 'accepted', iHaveSlot) ? (
                <Button
                  variant="secondary"
                  label={t('gatherings.illBringIt')}
                  accessibilityLabel={t('gatherings.illBringThis', { name: s.label })}
                  onPress={() => claim(s.id)}
                />
              ) : null}
            </Card>
          ))}
        </>
      ) : null}

      {me && !cancelled && me.rsvp !== 'declined' ? (
        <>
          <SectionTitle hint={t('gatherings.noteHint')}>{t('gatherings.dietaryNote')}</SectionTitle>
          <TextField
            label={t('gatherings.dietaryNoteLabel')}
            value={note}
            onChangeText={setNote}
            maxLength={280}
            multiline
          />
          <Button
            variant="secondary"
            label={t('gatherings.saveNote')}
            disabled={note.trim() === savedNote.trim() || actions.note.isPending}
            onPress={saveNote}
          />
        </>
      ) : null}

      {accepted && d.guests.length > 0 ? (
        <>
          <SectionTitle>{t('gatherings.goingTitle', { count: d.counts.accepted })}</SectionTitle>
          <Txt>
            {d.guests
              .filter((x) => x.status === 'accepted')
              .map((x) => x.author.display_name)
              .join(', ')}
          </Txt>
        </>
      ) : null}

      {d.is_host && !cancelled ? (
        <>
          <SectionTitle>{t('gatherings.hostTools')}</SectionTitle>
          <Button
            icon="👥"
            label={
              d.counts.pending
                ? t('gatherings.guestsWithRequests', { count: d.counts.pending })
                : t('gatherings.guests')
            }
            onPress={() => router.push({ pathname: '/gatherings/[id]/guests', params: { id } })}
          />
          <Button
            variant="secondary"
            icon="🔗"
            label={t('gatherings.shareLink')}
            accessibilityHint={t('gatherings.shareLinkHint')}
            disabled={actions.link.isPending}
            onPress={shareLink}
          />
          <Button variant="danger" label={t('gatherings.cancelAction')} onPress={cancel} />
        </>
      ) : null}
    </Screen>
  );
}
