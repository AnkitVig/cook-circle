import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FlatList, RefreshControl, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useChatAvailable, useChatUnread } from '@/data/chat';
import { useSwitch } from '@/data/cycle2';
import {
  useCommunityAvailable,
  useFollowingFeed,
  useForYouFeed,
  useInbox,
  useMyPublicProfile,
} from '@/data/community';
import { useCirclesAvailable, useGatheringsAvailable } from '@/data/social-circle';
import { coldStart, mergePages } from '@/features/community-model';
import type { Post } from '@/features/community-types';
import { PostCard } from '@/features/post-card';
import { Banner, ErrorState, SkeletonList } from '@/ui/kit';
import { Button, Card, EmptyState, Segmented, SectionTitle, Txt } from '@/ui/primitives';
import { space, useTheme } from '@/ui/theme';

type Tab = 'following' | 'for_you';

/**
 * Community (E12–E15). Hidden unless `social.enabled` and the account is adult-attested
 * (D-200). Reading is open; posting, comments, reactions and follows need a public profile.
 * No leaderboards, streaks or "top cooks" (constitution VIII).
 */
export default function CommunityScreen() {
  const { t } = useTranslation();
  const theme = useTheme();
  const available = useCommunityAvailable();
  const forYouOn = useSwitch('social.for_you.enabled');
  const posting = useSwitch('social.posting.enabled');
  const profile = useMyPublicProfile();
  const circlesOn = useCirclesAvailable();
  const gatheringsOn = useGatheringsAvailable();
  const [tab, setTab] = useState<Tab>('following');
  const following = useFollowingFeed();
  const forYou = useForYouFeed(available && forYouOn && tab === 'for_you');
  const inbox = useInbox();
  const unread = inbox.data?.pages[0]?.unread_count ?? 0;
  const chat = useChatAvailable();
  const chatUnread = useChatUnread();

  const items: Post[] = useMemo(() => {
    if (tab === 'for_you') return forYou.data?.items ?? [];
    return mergePages(following.data?.pages ?? []);
  }, [tab, following.data, forYou.data]);
  const cooked = useMemo(
    () => (tab === 'following' ? coldStart(items, following.data?.pages[0]?.cooked_this_week) : []),
    [tab, items, following.data],
  );

  if (!available) {
    return (
      <SafeAreaView
        edges={['top']}
        style={{ flex: 1, backgroundColor: theme.bg, padding: space.lg }}>
        <EmptyState
          emoji="🫶"
          title={t('community.unavailableTitle')}
          body={t('community.unavailableBody')}
        />
      </SafeAreaView>
    );
  }

  const active = tab === 'for_you' ? forYou : following;
  const hasProfile = !!profile.data;
  const findPeople = () => router.push('/community/search');

  const header = (
    <View style={{ gap: space.md, marginBottom: space.md }}>
      <Txt variant="display" accessibilityRole="header">
        {t('community.title')}
      </Txt>
      <Txt tone="muted">{t('community.intro')}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        <Button variant="secondary" icon="🔎" label={t('community.search')} onPress={findPeople} />
        <Button
          variant="secondary"
          icon="🔔"
          label={unread > 0 ? t('community.inboxUnread', { count: unread }) : t('community.inbox')}
          onPress={() => router.push('/community/notifications')}
        />
        {chat ? (
          <Button
            variant="secondary"
            icon="💬"
            label={chatUnread > 0 ? t('chat.titleUnread', { count: chatUnread }) : t('chat.title')}
            onPress={() => router.push('/chat')}
          />
        ) : null}
        {hasProfile ? (
          <Button
            variant="secondary"
            icon="👤"
            label={t('community.myProfile')}
            onPress={() =>
              router.push({
                pathname: '/community/profile/[handle]',
                params: { handle: profile.data!.handle },
              })
            }
          />
        ) : null}
      </View>

      {profile.isSuccess && !hasProfile ? (
        <Card style={{ gap: space.sm }}>
          <Txt variant="heading">{t('community.joinTitle')}</Txt>
          <Txt tone="muted">{t('community.joinBody')}</Txt>
          <Button
            label={t('community.joinAction')}
            onPress={() => router.push('/community/setup')}
          />
        </Card>
      ) : null}

      {hasProfile && posting ? (
        <Button
          icon="📣"
          label={t('share.button')}
          accessibilityHint={t('share.buttonHint')}
          onPress={() => router.push('/share')}
        />
      ) : null}

      {hasProfile && (circlesOn || gatheringsOn) ? (
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          {circlesOn ? (
            <Button
              variant="secondary"
              icon="🔒"
              label={t('circles.title')}
              onPress={() => router.push('/circles')}
              style={{ flex: 1 }}
            />
          ) : null}
          {gatheringsOn ? (
            <Button
              variant="secondary"
              icon="🥘"
              label={t('gatherings.title')}
              onPress={() => router.push('/gatherings')}
              style={{ flex: 1 }}
            />
          ) : null}
        </View>
      ) : null}

      {forYouOn ? (
        <Segmented<Tab>
          value={tab}
          onChange={setTab}
          options={[
            { value: 'following', label: t('community.following') },
            { value: 'for_you', label: t('community.forYou') },
          ]}
        />
      ) : null}
    </View>
  );

  const footer = (
    <View style={{ gap: space.md, paddingBottom: space.xxl }}>
      {tab === 'following' && following.hasNextPage ? (
        <Button
          variant="ghost"
          label={following.isFetchingNextPage ? t('common.loading') : t('community.loadMore')}
          disabled={following.isFetchingNextPage}
          onPress={() => void following.fetchNextPage()}
        />
      ) : null}
      {cooked.length > 0 ? (
        <>
          <SectionTitle hint={t('community.cookedThisWeekHint')}>
            {t('community.cookedThisWeek')}
          </SectionTitle>
          {cooked.map((p) => (
            <PostCard key={p.id} post={p} />
          ))}
        </>
      ) : null}
    </View>
  );

  return (
    <SafeAreaView edges={['top']} style={{ flex: 1, backgroundColor: theme.bg }}>
      <FlatList
        data={active.isPending || active.isError ? [] : items}
        keyExtractor={(p) => p.id}
        renderItem={({ item }) => <PostCard post={item} />}
        ItemSeparatorComponent={() => <View style={{ height: space.md }} />}
        contentContainerStyle={{ padding: space.lg }}
        ListHeaderComponent={header}
        ListFooterComponent={footer}
        ListEmptyComponent={
          active.isPending ? (
            <SkeletonList count={2} height={260} />
          ) : active.isError ? (
            <ErrorState onRetry={() => void active.refetch()} />
          ) : tab === 'following' ? (
            <EmptyState
              emoji="🫶"
              title={t('community.emptyFollowingTitle')}
              body={t('community.emptyFollowing')}>
              <Button label={t('community.search')} onPress={findPeople} />
            </EmptyState>
          ) : (
            <Banner icon="✨">{t('community.emptyForYou')}</Banner>
          )
        }
        onEndReachedThreshold={0.4}
        onEndReached={() => {
          if (tab === 'following' && following.hasNextPage && !following.isFetchingNextPage) {
            void following.fetchNextPage();
          }
        }}
        refreshControl={
          <RefreshControl
            refreshing={active.isRefetching && !following.isFetchingNextPage}
            onRefresh={() => {
              void active.refetch();
              void inbox.refetch();
            }}
            tintColor={theme.primary}
          />
        }
      />
    </SafeAreaView>
  );
}
