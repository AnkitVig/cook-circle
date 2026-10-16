import { router, useLocalSearchParams } from 'expo-router';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { View } from 'react-native';

import {
  useBlock,
  useFollow,
  useMute,
  useMyPublicProfile,
  useProfile,
  useProfilePosts,
} from '@/data/community';
import { Avatar } from '@/features/avatar';
import { isMutualFollow } from '@/features/chat-model';
import { MessageButton } from '@/features/chat-parts';
import { mergePages } from '@/features/community-model';
import { PostCard } from '@/features/post-card';
import { SafetyMenu } from '@/features/safety-menu';
import { isApiError } from '@/lib/api-error';
import { Banner, ErrorState, LinkRow, SkeletonList } from '@/ui/kit';
import { Button, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** A public profile. Follower counts are shown plainly; no rankings (constitution VIII). */
export default function ProfileScreen() {
  const { t } = useTranslation();
  const { handle } = useLocalSearchParams<{ handle: string }>();
  const profile = useProfile(handle);
  const posts = useProfilePosts(handle);
  const mine = useMyPublicProfile();
  const followM = useFollow();
  const blockM = useBlock();
  const muteM = useMute();
  const items = useMemo(() => mergePages(posts.data?.pages ?? []), [posts.data]);

  if (profile.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={2} />
      </Screen>
    );
  }
  if (profile.isError || !profile.data) {
    return (
      <Screen edges={[]}>
        {isApiError(profile.error, 404) ? (
          <EmptyState emoji="🤔" title={t('community.profileGone')} body="" />
        ) : (
          <ErrorState onRetry={() => void profile.refetch()} />
        )}
      </Screen>
    );
  }

  const p = profile.data;
  const rel = p.relationship;
  const canFollow = !!mine.data && !rel.is_me && !rel.blocked;

  const followLabel = rel.following
    ? t('community.unfollow')
    : rel.follow_requested
      ? t('community.requested')
      : p.is_private
        ? t('community.requestFollow')
        : t('community.follow');

  return (
    <Screen
      edges={[]}
      refreshing={profile.isRefetching}
      onRefresh={() => {
        void profile.refetch();
        void posts.refetch();
      }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
        <Avatar mediaId={p.avatar_media_id} name={p.display_name} size={72} />
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="title" accessibilityRole="header">
            {p.display_name}
            {p.verified_kind ? ' ✓' : ''}
          </Txt>
          <Txt tone="muted">{`@${p.handle}${p.is_private ? ` · ${t('community.private')}` : ''}`}</Txt>
        </View>
        {!rel.is_me ? (
          <SafetyMenu
            target="profile"
            targetId={p.id}
            handle={p.handle}
            label={t('community.profileOf', { name: p.display_name })}
          />
        ) : null}
      </View>
      {p.bio ? <Txt style={{ marginTop: space.md }}>{p.bio}</Txt> : null}
      <Txt variant="caption" tone="muted" style={{ marginTop: space.sm }}>
        {[
          t('community.followersCount', { count: p.followers }),
          t('community.followingCount', { count: p.following }),
          p.posts !== null ? t('community.postsCount', { count: p.posts }) : null,
          rel.follows_me ? t('community.followsYou') : null,
        ]
          .filter(Boolean)
          .join(' · ')}
      </Txt>

      <View style={{ gap: space.sm, marginTop: space.lg }}>
        {rel.is_me ? (
          <>
            <Button
              variant="secondary"
              label={t('community.editProfile')}
              onPress={() => router.push('/community/setup')}
            />
            <LinkRow
              emoji="📥"
              title={t('community.requests')}
              onPress={() => router.push('/community/requests')}
            />
            <LinkRow
              emoji="⛔"
              title={t('community.blockedMuted')}
              onPress={() => router.push('/community/blocks')}
            />
            <LinkRow
              emoji="🛡️"
              title={t('moderation.title')}
              onPress={() => router.push('/community/moderation')}
            />
          </>
        ) : rel.blocked ? (
          <Button
            variant="secondary"
            label={t('safety.unblock', { handle: p.handle })}
            disabled={blockM.isPending}
            onPress={() => blockM.mutate({ handle: p.handle, on: false })}
          />
        ) : (
          <>
            {canFollow ? (
              <Button
                variant={rel.following || rel.follow_requested ? 'secondary' : 'primary'}
                label={followLabel}
                disabled={followM.isPending}
                onPress={() =>
                  followM.mutate({ handle: p.handle, on: !(rel.following || rel.follow_requested) })
                }
              />
            ) : !mine.data ? (
              <Txt variant="caption" tone="muted">
                {t('community.needProfile')}
              </Txt>
            ) : null}
            <MessageButton userId={p.id} mutual={isMutualFollow(rel)} />
            {rel.muted ? (
              <Button
                variant="ghost"
                label={t('safety.unmute', { handle: p.handle })}
                onPress={() => muteM.mutate({ handle: p.handle, on: false })}
              />
            ) : null}
          </>
        )}
      </View>

      {rel.blocked ? (
        <View style={{ marginTop: space.lg }}>
          <Banner icon="⛔">{t('community.youBlocked')}</Banner>
        </View>
      ) : !p.posts_visible ? (
        <View style={{ marginTop: space.lg }}>
          <Banner icon="🔒">{t('community.privatePosts')}</Banner>
        </View>
      ) : (
        <>
          <SectionTitle>{t('community.cooks')}</SectionTitle>
          {posts.isPending ? (
            <SkeletonList count={1} height={260} />
          ) : items.length === 0 ? (
            <Txt tone="muted">{t('community.noPosts')}</Txt>
          ) : (
            <View style={{ gap: space.md }}>
              {items.map((post) => (
                <PostCard key={post.id} post={post} />
              ))}
              {posts.hasNextPage ? (
                <Button
                  variant="ghost"
                  label={t('community.loadMore')}
                  disabled={posts.isFetchingNextPage}
                  onPress={() => void posts.fetchNextPage()}
                />
              ) : null}
            </View>
          )}
        </>
      )}
    </Screen>
  );
}
