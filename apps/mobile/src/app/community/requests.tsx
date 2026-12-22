import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import { useDecideFollowRequest, useDecideTag, useRequests } from '@/data/community';
import { Avatar } from '@/features/avatar';
import { ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** Follow requests (private accounts) and tag requests: nothing happens until you decide. */
export default function RequestsScreen() {
  const { t } = useTranslation();
  const { follows, tags } = useRequests();
  const decideFollow = useDecideFollowRequest();
  const decideTag = useDecideTag();

  return (
    <Screen
      edges={[]}
      refreshing={follows.isRefetching || tags.isRefetching}
      onRefresh={() => {
        void follows.refetch();
        void tags.refetch();
      }}>
      <SectionTitle hint={t('community.followRequestsHint')}>
        {t('community.followRequests')}
      </SectionTitle>
      {follows.isPending ? (
        <SkeletonList count={1} height={70} />
      ) : follows.isError ? (
        <ErrorState onRetry={() => void follows.refetch()} />
      ) : (follows.data ?? []).length === 0 ? (
        <Txt tone="muted">{t('community.noRequests')}</Txt>
      ) : (
        <View style={{ gap: space.sm }}>
          {(follows.data ?? []).map((r) => (
            <Card key={r.requester.handle} style={{ gap: space.sm }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <Avatar mediaId={r.requester.avatar_media_id} name={r.requester.display_name} />
                <View style={{ flex: 1 }}>
                  <Txt variant="label">{r.requester.display_name}</Txt>
                  <Txt variant="caption" tone="muted">{`@${r.requester.handle}`}</Txt>
                </View>
              </View>
              <View style={{ flexDirection: 'row', gap: space.sm }}>
                <Button
                  label={t('community.approve')}
                  accessibilityLabel={t('community.approveLabel', {
                    name: r.requester.display_name,
                  })}
                  disabled={decideFollow.isPending}
                  onPress={() => decideFollow.mutate({ handle: r.requester.handle, approve: true })}
                  style={{ flex: 1 }}
                />
                <Button
                  variant="secondary"
                  label={t('community.decline')}
                  accessibilityLabel={t('community.declineLabel', {
                    name: r.requester.display_name,
                  })}
                  disabled={decideFollow.isPending}
                  onPress={() =>
                    decideFollow.mutate({ handle: r.requester.handle, approve: false })
                  }
                  style={{ flex: 1 }}
                />
              </View>
            </Card>
          ))}
        </View>
      )}

      <SectionTitle hint={t('community.tagRequestsHint')}>
        {t('community.tagRequests')}
      </SectionTitle>
      {tags.isPending ? (
        <SkeletonList count={1} height={70} />
      ) : tags.isError ? (
        <ErrorState onRetry={() => void tags.refetch()} />
      ) : (tags.data ?? []).length === 0 ? (
        <Txt tone="muted">{t('community.noTagRequests')}</Txt>
      ) : (
        <View style={{ gap: space.sm }}>
          {(tags.data ?? []).map((r) => (
            <Card key={r.post_id} style={{ gap: space.sm }}>
              <Txt>{t('community.tagAsk', { name: r.author.display_name })}</Txt>
              <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
                <Button
                  variant="ghost"
                  label={t('community.viewPost')}
                  onPress={() =>
                    router.push({ pathname: '/community/post/[id]', params: { id: r.post_id } })
                  }
                />
                <Button
                  label={t('community.tagAccept')}
                  disabled={decideTag.isPending}
                  onPress={() => decideTag.mutate({ postId: r.post_id, accept: true })}
                />
                <Button
                  variant="secondary"
                  label={t('community.tagDecline')}
                  disabled={decideTag.isPending}
                  onPress={() => decideTag.mutate({ postId: r.post_id, accept: false })}
                />
              </View>
            </Card>
          ))}
        </View>
      )}
    </Screen>
  );
}
