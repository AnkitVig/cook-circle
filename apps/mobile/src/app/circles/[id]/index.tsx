import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import { useMyUserId } from '@/data/chat';
import { useCircle, useCircleActions, useCircleFeed, useCircleMembers } from '@/data/social-circle';
import { PostCard } from '@/features/post-card';
import { ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Pill, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/**
 * One circle (spec 020 US2): what members shared here, who's in, and invite/leave. Posts shared
 * to a circle are seen only by its members (T56).
 */
export default function CircleScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const circle = useCircle(id);
  const members = useCircleMembers(id);
  const feed = useCircleFeed(id);
  const actions = useCircleActions(id);
  const myId = useMyUserId();

  if (circle.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={3} />
      </Screen>
    );
  }
  if (circle.isError || !circle.data) {
    return (
      <Screen edges={[]}>
        <ErrorState onRetry={() => circle.refetch()} />
      </Screen>
    );
  }
  const c = circle.data;
  const isOwner = c.my_role === 'owner';
  const canManage = c.my_role === 'owner' || c.my_role === 'admin';

  const leave = () =>
    Alert.alert(t('circles.leaveTitle', { name: c.name }), t('circles.leaveBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('circles.leave'),
        style: 'destructive',
        onPress: async () => {
          if (myId) await actions.remove.mutateAsync(myId);
          router.back();
        },
      },
    ]);

  const destroy = () =>
    Alert.alert(t('circles.deleteTitle', { name: c.name }), t('circles.deleteBody'), [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.delete'),
        style: 'destructive',
        onPress: async () => {
          await actions.destroy.mutateAsync();
          router.back();
        },
      },
    ]);

  const removeMember = (userId: string, name: string) =>
    Alert.alert(t('circles.removeTitle', { name }), undefined, [
      { text: t('common.cancel'), style: 'cancel' },
      {
        text: t('common.remove'),
        style: 'destructive',
        onPress: () => actions.remove.mutate(userId),
      },
    ]);

  return (
    <Screen edges={[]} contentStyle={{ gap: space.sm }}>
      <Stack.Screen options={{ title: c.name }} />
      <Card style={{ gap: space.xs }}>
        <Txt variant="heading" accessibilityRole="header">{`🔒 ${c.name}`}</Txt>
        {c.description ? <Txt tone="muted">{c.description}</Txt> : null}
        <Txt variant="caption" tone="muted">
          {t('circles.privateNote', { count: c.member_count, cap: c.member_cap })}
        </Txt>
      </Card>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        <Button
          icon="📣"
          label={t('circles.shareHere')}
          onPress={() => router.push('/share')}
          style={{ flex: 1 }}
        />
        {canManage ? (
          <Button
            variant="secondary"
            icon="➕"
            label={t('circles.invite')}
            onPress={() => router.push({ pathname: '/circles/[id]/invite', params: { id } })}
            style={{ flex: 1 }}
          />
        ) : null}
      </View>

      <SectionTitle>{t('circles.recent')}</SectionTitle>
      {feed.isPending ? (
        <SkeletonList count={2} />
      ) : (feed.data?.items ?? []).length === 0 ? (
        <EmptyState emoji="🍲" title={t('circles.quietTitle')} body={t('circles.quietBody')} />
      ) : (
        (feed.data?.items ?? []).map((p) => <PostCard key={p.id} post={p} />)
      )}

      <SectionTitle>{t('circles.membersTitle')}</SectionTitle>
      {(members.data ?? []).map((m) => (
        <Card key={m.user_id} style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
          <View style={{ flex: 1 }}>
            <Txt variant="label">{m.author.display_name}</Txt>
            <Txt variant="caption" tone="muted">{`@${m.author.handle}`}</Txt>
          </View>
          {m.role !== 'member' ? <Pill tone="neutral" label={t(`circles.role_${m.role}`)} /> : null}
          {isOwner && m.role !== 'owner' ? (
            <Button
              variant="ghost"
              label={m.role === 'admin' ? t('circles.makeMember') : t('circles.makeAdmin')}
              onPress={() =>
                actions.role.mutate({
                  userId: m.user_id,
                  role: m.role === 'admin' ? 'member' : 'admin',
                })
              }
            />
          ) : null}
          {canManage && m.role !== 'owner' && m.user_id !== myId ? (
            <Button
              variant="ghost"
              label={t('common.remove')}
              accessibilityLabel={t('circles.removeTitle', { name: m.author.display_name })}
              onPress={() => removeMember(m.user_id, m.author.display_name)}
            />
          ) : null}
        </Card>
      ))}

      {isOwner ? (
        <Button variant="danger" label={t('circles.delete')} onPress={destroy} />
      ) : (
        <Button variant="danger" label={t('circles.leave')} onPress={leave} />
      )}
    </Screen>
  );
}
