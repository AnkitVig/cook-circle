import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Pressable, View } from 'react-native';

import { useGatherings, useGatheringsAvailable } from '@/data/social-circle';
import { KIND_EMOJI, statusKey } from '@/features/gathering-model';
import { ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Pill, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space, TOUCH } from '@/ui/theme';

/** Potlucks, lunches and dinners you host or are invited to (spec 020 US3). */
export default function GatheringsScreen() {
  const { t, i18n } = useTranslation();
  const available = useGatheringsAvailable();
  const list = useGatherings();
  const [now] = useState(() => Date.now());

  if (!available) {
    return (
      <Screen edges={[]}>
        <EmptyState emoji="🥘" title={t('gatherings.offTitle')} body={t('gatherings.offBody')} />
      </Screen>
    );
  }
  if (list.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={3} />
      </Screen>
    );
  }
  if (list.isError) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => list.refetch()} />
      </Screen>
    );
  }
  const items = list.data ?? [];
  const upcoming = items.filter((g) => new Date(g.starts_at).getTime() >= now - 6 * 3_600_000);
  const past = items.filter((g) => !upcoming.includes(g));

  const row = (g: (typeof items)[number]) => {
    const when = new Date(g.starts_at).toLocaleString(i18n.language, {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    });
    const status = t(statusKey(g.is_host, g.my_status ?? null, g.my_rsvp ?? null));
    return (
      <Pressable
        key={g.id}
        accessibilityRole="button"
        accessibilityLabel={`${g.title}. ${when}. ${g.neighbourhood}. ${status}`}
        onPress={() => router.push({ pathname: '/gatherings/[id]', params: { id: g.id } })}
        style={{ minHeight: TOUCH }}>
        <Card style={{ gap: space.xs }}>
          <Txt variant="heading">{`${KIND_EMOJI[g.kind]} ${g.title}`}</Txt>
          <Txt tone="muted">{`${when} · ${g.neighbourhood}`}</Txt>
          <View style={{ flexDirection: 'row', gap: space.xs, flexWrap: 'wrap' }}>
            {g.status === 'cancelled' ? (
              <Pill tone="caution" label={t('gatherings.cancelled')} />
            ) : (
              <Pill tone={g.is_host ? 'primary' : 'neutral'} label={status} />
            )}
          </View>
        </Card>
      </Pressable>
    );
  };

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Txt tone="muted">{t('gatherings.intro')}</Txt>
      <Button
        icon="➕"
        label={t('gatherings.new')}
        onPress={() => router.push('/gatherings/new')}
      />
      <SectionTitle>{t('gatherings.upcoming')}</SectionTitle>
      {upcoming.length === 0 ? (
        <EmptyState
          emoji="🥘"
          title={t('gatherings.emptyTitle')}
          body={t('gatherings.emptyBody')}
        />
      ) : (
        upcoming.map(row)
      )}
      {past.length > 0 ? (
        <>
          <SectionTitle>{t('gatherings.past')}</SectionTitle>
          {past.map(row)}
        </>
      ) : null}
    </Screen>
  );
}
