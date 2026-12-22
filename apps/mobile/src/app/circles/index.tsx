import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useCircleActions, useCircles, useCirclesAvailable } from '@/data/social-circle';
import { useActionKey } from '@/lib/use-action-key';
import { ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

type CircleRow = {
  id: string;
  name: string;
  description: string | null;
  member_count: number;
};

function Invitation({ circle }: { circle: CircleRow }) {
  const { t } = useTranslation();
  const actions = useCircleActions(circle.id);
  const key = useActionKey();
  return (
    <Card style={{ gap: space.sm }}>
      <Txt variant="heading">{`🔒 ${circle.name}`}</Txt>
      {circle.description ? <Txt tone="muted">{circle.description}</Txt> : null}
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        <Button
          label={t('circles.join')}
          disabled={actions.join.isPending}
          onPress={async () => {
            await actions.join.mutateAsync({ key: key.for(`join:${circle.id}`) });
            key.succeeded();
            router.push({ pathname: '/circles/[id]', params: { id: circle.id } });
          }}
          style={{ flex: 1 }}
        />
      </View>
    </Card>
  );
}

/** Private circles (spec 020 US2): small, invite-only groups. No public list, no search. */
export default function CirclesScreen() {
  const { t } = useTranslation();
  const available = useCirclesAvailable();
  const circles = useCircles();

  if (!available) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🔒" title={t('circles.offTitle')} body={t('circles.offBody')} />
      </Screen>
    );
  }
  if (circles.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={3} />
      </Screen>
    );
  }
  if (circles.isError) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => circles.refetch()} />
      </Screen>
    );
  }
  const mine = circles.data?.circles ?? [];
  const invites = circles.data?.invitations ?? [];

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Txt tone="muted">{t('circles.intro')}</Txt>
      <Button icon="➕" label={t('circles.new')} onPress={() => router.push('/circles/new')} />
      {invites.length > 0 ? (
        <>
          <SectionTitle>{t('circles.invitations')}</SectionTitle>
          {invites.map((c) => (
            <Invitation key={c.id} circle={c} />
          ))}
        </>
      ) : null}
      <SectionTitle>{t('circles.yours')}</SectionTitle>
      {mine.length === 0 ? (
        <EmptyState emoji="🫶" title={t('circles.emptyTitle')} body={t('circles.emptyBody')} />
      ) : (
        mine.map((c) => (
          <Button
            key={c.id}
            variant="secondary"
            icon="🔒"
            label={`${c.name} · ${t('circles.members', { count: c.member_count })}`}
            onPress={() => router.push({ pathname: '/circles/[id]', params: { id: c.id } })}
          />
        ))
      )}
    </Screen>
  );
}
