import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { Alert, Pressable, StyleSheet, View } from 'react-native';

import { publicMediaUrl, useDeletePost, useReact } from '@/data/community';
import { displayWithUnit } from '@/lib/nutrition-format';
import { Card, Pill, Txt } from '@/ui/primitives';
import { radius, space, TOUCH, useTheme } from '@/ui/theme';

import { Avatar } from './avatar';
import { variantSize, visibleMacros } from './community-model';
import type { Post } from './community-types';
import { hoursLeft } from './cooking-card';
import { SafetyMenu } from './safety-menu';

const REACTIONS = [
  { kind: 'like', emoji: '❤️' },
  { kind: 'yum', emoji: '😋' },
  { kind: 'want_to_cook', emoji: '👩‍🍳' },
] as const;

const ago = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

/**
 * One shared cook. No counts leaderboard, no streaks (constitution VIII). Macros appear only
 * when the author opted in, labelled as the recipe's per-serving estimate (T27, gap 8).
 */
export function PostCard({ post, detail = false }: { post: Post; detail?: boolean }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const reactM = useReact();
  const del = useDeletePost();
  const macros = visibleMacros(post);
  const photo = post.media[0];
  const size = photo ? variantSize(photo.variants, detail ? 1080 : 640) : null;
  const author = post.author;

  const openPost = () =>
    !detail && router.push({ pathname: '/community/post/[id]', params: { id: post.id } });

  const cooking = post.kind === 'cooking_tonight' || post.kind === 'cooking_week';
  const dishes = post.dishes ?? [];
  const left = hoursLeft(post.expires_at);

  const held = post.moderation_state === 'held_for_review';
  const hidden = post.moderation_state === 'hidden_by_moderation';

  return (
    <Card style={{ gap: space.sm, padding: space.md }}>
      <View style={styles.head}>
        <Pressable
          accessibilityRole="link"
          accessibilityLabel={t('community.openProfile', {
            name: author.display_name,
            handle: author.handle,
          })}
          onPress={() =>
            router.push({
              pathname: '/community/profile/[handle]',
              params: { handle: author.handle },
            })
          }
          style={styles.author}>
          <Avatar mediaId={author.avatar_media_id} name={author.display_name} />
          <View style={{ flex: 1 }}>
            <Txt variant="label" numberOfLines={1}>
              {author.display_name}
              {author.verified_kind ? ' ✓' : ''}
            </Txt>
            <Txt variant="caption" tone="muted" numberOfLines={1}>
              {`@${author.handle} · ${ago(post.created_at)}${
                post.circle
                  ? ` · ${t('share.inCircle', { name: post.circle.name })}`
                  : post.visibility === 'followers'
                    ? ` · ${t('community.followersOnly')}`
                    : ''
              }`}
            </Txt>
          </View>
        </Pressable>
        <SafetyMenu
          target="post"
          targetId={post.id}
          handle={post.is_mine ? null : author.handle}
          label={t('community.postBy', { name: author.display_name })}
          extra={
            post.is_mine
              ? [
                  {
                    label: t('community.deletePost'),
                    destructive: true,
                    onPress: () =>
                      Alert.alert(t('community.deletePostTitle'), t('community.deletePostBody'), [
                        { text: t('common.cancel'), style: 'cancel' },
                        {
                          text: t('common.delete'),
                          style: 'destructive',
                          onPress: () => {
                            del.mutate({ id: post.id });
                            if (detail) router.back();
                          },
                        },
                      ]),
                  },
                ]
              : undefined
          }
        />
      </View>

      {held ? <Pill tone="neutral" label={t('community.heldForReview')} /> : null}
      {hidden ? <Pill tone="neutral" label={t('community.hiddenByModeration')} /> : null}

      <Pressable
        accessibilityRole={detail ? undefined : 'button'}
        accessibilityLabel={
          detail
            ? undefined
            : [post.recipe?.title, ...dishes.map((d) => d.label), post.caption]
                .filter(Boolean)
                .join('. ') || t('community.openPost')
        }
        accessibilityHint={detail ? undefined : t('community.openPostHint')}
        disabled={detail}
        onPress={openPost}
        style={{ gap: space.sm }}>
        {photo && size ? (
          <Image
            source={{ uri: publicMediaUrl(photo.id, size) }}
            style={[styles.photo, { backgroundColor: theme.surfaceAlt }]}
            contentFit="cover"
            accessible
            accessibilityLabel={t('community.photoOf', {
              title: post.recipe?.title ?? t('community.aCook'),
            })}
          />
        ) : null}
        {post.is_food_update ? <Pill tone="neutral" label={t('community.kindUpdate')} /> : null}
        {cooking ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.xs }}>
            <Pill
              tone="primary"
              label={t(post.kind === 'cooking_tonight' ? 'share.tonightPill' : 'share.weekPill')}
            />
            {left !== null ? (
              <Pill tone="neutral" label={t('share.hoursLeft', { count: left })} />
            ) : null}
          </View>
        ) : null}
        {cooking && dishes.length > 0 ? (
          <View
            accessible
            accessibilityLabel={t('share.dishesLabel', {
              dishes: dishes.map((d) => d.label).join(', '),
            })}
            style={{ gap: 2 }}>
            {dishes.map((d, i) => (
              <Txt key={`${d.label}-${i}`} variant="heading">{`🍲 ${d.label}`}</Txt>
            ))}
          </View>
        ) : null}
        {post.recipe ? (
          <Txt variant="heading">{`${post.recipe.emoji ?? '🍽️'} ${post.recipe.title}`}</Txt>
        ) : null}
        {post.caption ? <Txt>{post.caption}</Txt> : null}
      </Pressable>

      {macros ? (
        <View
          accessible
          accessibilityLabel={`${t('community.macrosLabel')}: ${t('recipe.calories')} ${displayWithUnit('energy_kcal', macros.energy_kcal)}, ${t('recipe.protein')} ${displayWithUnit('protein_g', macros.protein_g)}`}
          style={[styles.macros, { backgroundColor: theme.neutralSoft }]}>
          <Txt variant="caption" tone="muted">
            {`${t('community.macrosLabel')} · ${displayWithUnit('energy_kcal', macros.energy_kcal)} · P ${displayWithUnit('protein_g', macros.protein_g)} · C ${displayWithUnit('carb_g', macros.carb_g)} · F ${displayWithUnit('fat_g', macros.fat_g)}`}
          </Txt>
        </View>
      ) : null}

      {post.tags.length > 0 ? (
        <Txt variant="caption" tone="muted">
          {t('community.cookedWith', { names: post.tags.map((a) => a.display_name).join(', ') })}
        </Txt>
      ) : null}

      <View style={styles.actions}>
        {REACTIONS.map((r) => {
          const mine = post.my_reaction === r.kind;
          return (
            <Pressable
              key={r.kind}
              accessibilityRole="button"
              accessibilityState={{ selected: mine }}
              accessibilityLabel={t(`community.react_${r.kind}`)}
              onPress={() => reactM.mutate({ post, kind: mine ? null : r.kind })}
              style={[
                styles.react,
                {
                  backgroundColor: mine ? theme.primarySoft : 'transparent',
                  borderColor: theme.border,
                },
              ]}>
              <Txt>{r.emoji}</Txt>
            </Pressable>
          );
        })}
        <Txt variant="caption" tone="muted" style={{ marginLeft: space.xs }}>
          {t('community.reactions', { count: post.counts.reactions })}
        </Txt>
        <View style={{ flex: 1 }} />
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t('community.comments', { count: post.counts.comments })}
          disabled={detail}
          onPress={openPost}
          style={styles.commentsBtn}>
          <Txt
            variant="caption"
            tone="primary">{`💬 ${t('community.comments', { count: post.counts.comments })}`}</Txt>
        </Pressable>
      </View>
      {post.recipe && !post.recipe.community ? (
        <Pressable
          accessibilityRole="link"
          accessibilityLabel={t('community.openRecipe', { title: post.recipe.title })}
          onPress={() =>
            router.push({ pathname: '/recipe/[id]', params: { id: post.recipe!.recipe_id } })
          }
          style={styles.recipeLink}>
          <Txt variant="label" tone="primary">
            {t('community.openRecipe', { title: post.recipe.title })}
          </Txt>
        </Pressable>
      ) : post.recipe?.community ? (
        <Pressable
          accessibilityRole="link"
          accessibilityLabel={t('community.openRecipe', { title: post.recipe.title })}
          onPress={() =>
            router.push({ pathname: '/ugc/[id]', params: { id: post.recipe!.recipe_id } })
          }
          style={styles.recipeLink}>
          <Txt variant="label" tone="primary">
            {t('community.openRecipe', { title: post.recipe.title })}
          </Txt>
        </Pressable>
      ) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  author: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: TOUCH },
  photo: { width: '100%', aspectRatio: 4 / 3, borderRadius: radius.md },
  macros: { borderRadius: radius.sm, padding: space.sm },
  actions: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  react: {
    minWidth: TOUCH,
    minHeight: TOUCH,
    borderRadius: radius.pill,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  commentsBtn: { minHeight: TOUCH, justifyContent: 'center', paddingHorizontal: space.sm },
  recipeLink: { minHeight: TOUCH, justifyContent: 'center' },
});
