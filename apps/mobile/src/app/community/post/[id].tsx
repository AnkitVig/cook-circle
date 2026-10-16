import type { CommentOut } from 'api-client';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, View } from 'react-native';

import {
  useAddComment,
  useComments,
  useDecideTag,
  useDeleteComment,
  useMyPublicProfile,
  usePost,
  useRequests,
} from '@/data/community';
import { Avatar } from '@/features/avatar';
import { tagState } from '@/features/community-model';
import { PostCard } from '@/features/post-card';
import { SafetyMenu } from '@/features/safety-menu';
import { isApiError } from '@/lib/api-error';
import { signatureOf } from '@/lib/idempotency';
import { useActionKey } from '@/lib/use-action-key';
import { Banner, ErrorState, SkeletonList, TextField } from '@/ui/kit';
import { Button, Card, EmptyState, Screen, SectionTitle, Txt } from '@/ui/primitives';
import { space } from '@/ui/theme';

/** A post with its comments (one level of replies). Report/block/mute on every comment. */
export default function PostScreen() {
  const { t } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const post = usePost(id);
  const comments = useComments(id);
  const me = useMyPublicProfile();
  const { tags } = useRequests();
  const decideTag = useDecideTag();
  const add = useAddComment();
  const key = useActionKey();
  const [body, setBody] = useState('');
  const [replyTo, setReplyTo] = useState<CommentOut | null>(null);

  if (post.isPending) {
    return (
      <Screen edges={[]}>
        <SkeletonList count={1} height={300} />
      </Screen>
    );
  }
  if (post.isError || !post.data) {
    return (
      <Screen edges={[]}>
        {isApiError(post.error, 404) ? (
          <EmptyState emoji="🤔" title={t('community.postGone')} body="" />
        ) : (
          <ErrorState onRetry={() => void post.refetch()} />
        )}
      </Screen>
    );
  }

  const p = post.data;
  const myTag = tagState(p.id, me.data?.handle, p.tags, tags.data ?? []);
  const canWrite = !!me.data;

  const send = async () => {
    const text = body.trim();
    if (!text) return;
    const vars = { postId: p.id, body: text, parentId: replyTo?.id ?? null };
    try {
      await add.mutateAsync({ ...vars, key: key.for(signatureOf(vars)) });
      key.succeeded();
      setBody('');
      setReplyTo(null);
    } catch {
      // Banner below.
    }
  };

  return (
    <Screen
      edges={[]}
      refreshing={post.isRefetching}
      onRefresh={() => {
        void post.refetch();
        void comments.refetch();
      }}>
      <PostCard post={p} detail />

      {myTag === 'pending' ? (
        <Card style={{ gap: space.sm, marginTop: space.md }}>
          <Txt>{t('community.tagAsk', { name: p.author.display_name })}</Txt>
          <View style={{ flexDirection: 'row', gap: space.sm }}>
            <Button
              label={t('community.tagAccept')}
              onPress={() => decideTag.mutate({ postId: p.id, accept: true })}
              style={{ flex: 1 }}
            />
            <Button
              variant="secondary"
              label={t('community.tagDecline')}
              onPress={() => decideTag.mutate({ postId: p.id, accept: false })}
              style={{ flex: 1 }}
            />
          </View>
        </Card>
      ) : myTag === 'accepted' ? (
        <Button
          variant="ghost"
          label={t('community.tagRemove')}
          onPress={() => decideTag.mutate({ postId: p.id, accept: false })}
          style={{ marginTop: space.sm }}
        />
      ) : null}

      <SectionTitle>{t('community.comments', { count: p.counts.comments })}</SectionTitle>
      {comments.isPending ? (
        <SkeletonList count={2} height={60} />
      ) : comments.isError ? (
        <ErrorState onRetry={() => void comments.refetch()} />
      ) : (comments.data ?? []).length === 0 ? (
        <Txt tone="muted">{t('community.noComments')}</Txt>
      ) : (
        <View style={{ gap: space.sm }}>
          {(comments.data ?? []).map((cm) => (
            <CommentRow
              key={cm.id}
              comment={cm}
              postId={p.id}
              postIsMine={p.is_mine}
              onReply={canWrite ? () => setReplyTo(cm) : undefined}
            />
          ))}
        </View>
      )}

      {canWrite ? (
        <View style={{ gap: space.sm, marginTop: space.lg }}>
          {replyTo ? (
            <Banner icon="↩️">
              <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                <Txt variant="caption" style={{ flex: 1 }}>
                  {t('community.replyingTo', { name: replyTo.author?.display_name ?? '' })}
                </Txt>
                <Button
                  variant="ghost"
                  label={t('common.cancel')}
                  onPress={() => setReplyTo(null)}
                />
              </View>
            </Banner>
          ) : null}
          <TextField
            label={replyTo ? t('community.reply') : t('community.addComment')}
            value={body}
            onChangeText={setBody}
            maxLength={1000}
            multiline
          />
          {add.isError ? (
            <Banner tone="caution" icon="⚠️">
              {t('errors.saveFailed')}
            </Banner>
          ) : null}
          <Button
            label={t('community.send')}
            disabled={!body.trim() || add.isPending}
            onPress={send}
          />
        </View>
      ) : (
        <Txt variant="caption" tone="muted" style={{ marginTop: space.lg }}>
          {t('community.needProfile')}
        </Txt>
      )}
    </Screen>
  );
}

function CommentRow({
  comment,
  postId,
  postIsMine,
  onReply,
  nested = false,
}: {
  comment: CommentOut;
  postId: string;
  postIsMine: boolean;
  onReply?: () => void;
  nested?: boolean;
}) {
  const { t } = useTranslation();
  const del = useDeleteComment();
  const name = comment.author?.display_name ?? t('community.someone');
  const text = comment.deleted
    ? t('community.commentDeleted')
    : comment.moderation_state === 'hidden_by_moderation'
      ? t('community.hiddenByModeration')
      : (comment.body ?? comment.display ?? '');
  const canDelete = !comment.deleted && (comment.is_mine || postIsMine);
  return (
    <View style={{ marginLeft: nested ? space.xl : 0, gap: space.xs }}>
      <Card style={{ flexDirection: 'row', gap: space.sm, padding: space.md }}>
        {comment.author ? (
          <Avatar
            mediaId={comment.author.avatar_media_id}
            name={comment.author.display_name}
            size={32}
          />
        ) : null}
        <View style={{ flex: 1, gap: 2 }}>
          <Txt variant="label">{name}</Txt>
          <Txt tone={comment.deleted ? 'muted' : 'default'}>{text}</Txt>
          {onReply && !nested && !comment.deleted ? (
            <Button
              variant="ghost"
              label={t('community.reply')}
              accessibilityLabel={t('community.replyTo', { name })}
              onPress={onReply}
              style={{ alignSelf: 'flex-start', paddingHorizontal: 0 }}
            />
          ) : null}
        </View>
        {!comment.deleted ? (
          <SafetyMenu
            target="comment"
            targetId={comment.id}
            handle={comment.is_mine ? null : comment.author?.handle}
            label={t('community.commentBy', { name })}
            extra={
              canDelete
                ? [
                    {
                      label: t('community.deleteComment'),
                      destructive: true,
                      onPress: () =>
                        Alert.alert(t('community.deleteCommentTitle'), undefined, [
                          { text: t('common.cancel'), style: 'cancel' },
                          {
                            text: t('common.delete'),
                            style: 'destructive',
                            onPress: () => del.mutate({ id: comment.id, postId }),
                          },
                        ]),
                    },
                  ]
                : undefined
            }
          />
        ) : null}
      </Card>
      {(comment.replies ?? []).map((r) => (
        <CommentRow key={r.id} comment={r} postId={postId} postIsMine={postIsMine} nested />
      ))}
    </View>
  );
}
