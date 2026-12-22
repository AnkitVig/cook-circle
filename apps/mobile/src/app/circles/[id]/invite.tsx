import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { useCircle, useCircleActions } from '@/data/social-circle';
import { shareInvite } from '@/features/invite-share';
import { PeoplePicker, type Picked } from '@/features/people-picker';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner } from '@/ui/kit';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * Invite to a circle (spec 020 FR-008): pick friends who follow you, or share a single-use
 * link that expires in 7 days. People join only when they tap Join themselves.
 */
export default function CircleInviteScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const circle = useCircle(id);
  const actions = useCircleActions(id);
  const inviteKey = useActionKey();
  const linkKey = useActionKey();
  const [people, setPeople] = useState<Picked[]>([]);
  const [message, setMessage] = useState<{ tone: 'success' | 'caution'; text: string } | null>(
    null,
  );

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
          : isApiError(e, 'circle_full')
            ? t('circles.full')
            : t('errors.saveFailed'),
      });
    }
  };

  const link = async () => {
    try {
      const out = await actions.link.mutateAsync({ key: linkKey.for(`link:${id}`) });
      linkKey.succeeded();
      await shareInvite(t('circles.linkMessage', { name: circle.data?.name ?? '' }), out.path);
    } catch {
      setMessage({ tone: 'caution', text: t('errors.saveFailed') });
    }
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Txt variant="heading" accessibilityRole="header">
        {t('circles.inviteTo', { name: circle.data?.name ?? '' })}
      </Txt>
      {message ? (
        <Banner tone={message.tone} icon={message.tone === 'success' ? '✅' : '⚠️'}>
          {message.text}
        </Banner>
      ) : null}
      <SectionTitle>{t('circles.inviteFriends')}</SectionTitle>
      <PeoplePicker selected={people} onChange={setPeople} />
      <Button
        label={t('circles.sendInvites', { count: people.length })}
        disabled={people.length === 0 || actions.invite.isPending}
        onPress={invite}
      />
      <SectionTitle>{t('circles.orLink')}</SectionTitle>
      <Card style={{ gap: space.sm }}>
        <Txt tone="muted">{t('circles.linkExplain')}</Txt>
        <Button
          variant="secondary"
          icon="🔗"
          label={t('circles.shareLink')}
          disabled={actions.link.isPending}
          onPress={link}
        />
      </Card>
      <Button variant="ghost" label={t('common.done')} onPress={() => router.back()} />
    </Screen>
  );
}
