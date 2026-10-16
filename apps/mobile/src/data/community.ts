import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type QueryKey,
} from '@tanstack/react-query';
import {
  acceptTag,
  appealModeration,
  approveFollowRequest,
  block,
  checkHandle,
  confirmIngredientLine,
  createComment,
  createMediaUpload,
  createPost,
  createPublicProfile,
  createReport,
  createUserRecipe,
  declineFollowRequest,
  declineTag,
  deleteComment,
  deletePost,
  deletePublicProfile,
  deleteUserRecipe,
  follow,
  getFeed,
  getForYouFeed,
  getMedia,
  getMyPublicProfile,
  getPost,
  getProfile,
  getProfilePosts,
  getSocialNotificationPreferences,
  getUserRecipe,
  listBlocks,
  listComments,
  listFollowRequests,
  listMutes,
  listMyModerationCases,
  listMyUserRecipes,
  listNotifications,
  listTagRequests,
  markNotificationsRead,
  mute,
  parseIngredientLines,
  react,
  remixUserRecipe,
  searchCommunity,
  setUserRecipeTier,
  unblock,
  unfollow,
  unmute,
  unreact,
  updatePost,
  updatePublicProfile,
  updateSocialNotificationPreferences,
  updateUserRecipe,
  type PostIn,
  type PublicProfileIn,
  type PublicProfilePatch,
  type RecipeIn,
  type ReportIn,
  type SocialPref,
} from 'api-client';

import { uploadState } from '@/features/chat-model';
import type { FeedPage, Post } from '@/features/community-types';
import { newKey } from '@/lib/api';
import { isApiError, unwrap } from '@/lib/api-error';
import { accountsAvailable, env } from '@/lib/env';
import { idempotencyHeaders } from '@/lib/idempotency';
import { qk } from '@/lib/query-keys';
import { supabase } from '@/lib/supabase';

import { useSwitch } from './cycle2';
import { useAccountUserId, useMe } from './hooks';

const idem = (vars: object) => idempotencyHeaders(vars, newKey);
const c = (userId: string | null, ...rest: unknown[]) =>
  ['account', userId ?? 'none', 'community', ...rest] as const;

/** Community is available only to adult-attested accounts with `social.enabled` (D-200). */
export function useCommunityAvailable(): boolean {
  const social = useSwitch('social.enabled');
  const me = useMe();
  return social && !!me.data?.profile.adult_attested;
}

function useInvalidateCommunity() {
  const userId = useAccountUserId();
  const qc = useQueryClient();
  return (...parts: unknown[][]) =>
    Promise.all(
      (parts.length ? parts : [[]]).map((p) =>
        qc.invalidateQueries({ queryKey: c(userId, ...p) as unknown as QueryKey }),
      ),
    );
}

// ---- My public profile ----------------------------------------------------------------------

export function useMyPublicProfile() {
  const userId = useAccountUserId();
  const available = useCommunityAvailable();
  return useQuery({
    queryKey: c(userId, 'my-profile'),
    queryFn: async () => {
      try {
        return await unwrap(getMyPublicProfile());
      } catch (e) {
        if (isApiError(e, 'not_found')) return null; // not opted in yet
        throw e;
      }
    },
    enabled: !!userId && available,
  });
}

export function useHandleCheck(handle: string) {
  return useQuery({
    queryKey: ['community-handle', handle],
    queryFn: () => unwrap(checkHandle({ query: { handle } })),
    enabled: handle.length >= 3,
    staleTime: 30_000,
  });
}

export function useSaveMyProfile() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { create: boolean; body: PublicProfileIn | PublicProfilePatch }) =>
      v.create
        ? unwrap(createPublicProfile({ body: v.body as PublicProfileIn }))
        : unwrap(updatePublicProfile({ body: v.body as PublicProfilePatch })),
    onSettled: () => invalidate(['my-profile'], ['profile']),
  });
}

export function useLeaveCommunity() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: () => unwrap(deletePublicProfile()),
    onSettled: () => invalidate(),
  });
}

// ---- Feeds (keyset pagination, T41) ---------------------------------------------------------

export function useFollowingFeed() {
  const userId = useAccountUserId();
  const available = useCommunityAvailable();
  return useInfiniteQuery({
    queryKey: c(userId, 'feed', 'following'),
    queryFn: ({ pageParam }) =>
      unwrap(
        getFeed({ query: { cursor: pageParam ?? null, limit: 20 } }),
      ) as Promise<unknown> as Promise<FeedPage>,
    initialPageParam: null as string | null,
    getNextPageParam: (last: FeedPage) => last.next_cursor ?? undefined,
    enabled: !!userId && available,
  });
}

export function useForYouFeed(enabled: boolean) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'feed', 'for-you'),
    queryFn: () =>
      unwrap(getForYouFeed({ query: { limit: 20 } })) as Promise<unknown> as Promise<FeedPage>,
    enabled: !!userId && enabled,
  });
}

export function useProfile(handle: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'profile', handle),
    queryFn: () => unwrap(getProfile({ path: { handle: handle! } })),
    enabled: !!userId && !!handle,
  });
}

export function useProfilePosts(handle: string | undefined) {
  const userId = useAccountUserId();
  return useInfiniteQuery({
    queryKey: c(userId, 'profile', handle, 'posts'),
    queryFn: ({ pageParam }) =>
      unwrap(
        getProfilePosts({
          path: { handle: handle! },
          query: { cursor: pageParam ?? null, limit: 20 },
        }),
      ) as Promise<unknown> as Promise<FeedPage>,
    initialPageParam: null as string | null,
    getNextPageParam: (last: FeedPage) => last.next_cursor ?? undefined,
    enabled: !!userId && !!handle,
  });
}

export function usePost(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'post', id),
    queryFn: () => unwrap(getPost({ path: { post_id: id! } })) as Promise<unknown> as Promise<Post>,
    enabled: !!userId && !!id,
  });
}

export function useComments(postId: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'post', postId, 'comments'),
    queryFn: () => unwrap(listComments({ path: { post_id: postId! } })),
    enabled: !!userId && !!postId,
  });
}

/** Updates one post everywhere it is cached (feeds, profile lists, detail). */
function usePatchPostInCache() {
  const userId = useAccountUserId();
  const qc = useQueryClient();
  return (postId: string, patch: (p: Post) => Post) => {
    const fix = (p: Post) => (p.id === postId ? patch(p) : p);
    qc.setQueriesData<InfiniteData<FeedPage> | FeedPage | Post>(
      { queryKey: c(userId) as unknown as QueryKey },
      (old) => {
        if (!old || typeof old !== 'object') return old;
        if ('pages' in old) {
          return {
            ...old,
            pages: old.pages.map((pg) => ({
              ...pg,
              items: pg.items.map(fix),
              cooked_this_week: pg.cooked_this_week?.map(fix) ?? pg.cooked_this_week,
            })),
          };
        }
        if ('items' in old && Array.isArray((old as FeedPage).items)) {
          return { ...(old as FeedPage), items: (old as FeedPage).items.map(fix) };
        }
        if ('author' in old && (old as Post).id === postId) return patch(old as Post);
        return old;
      },
    );
  };
}

// ---- Post writes ----------------------------------------------------------------------------

export function useCreatePost() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { body: PostIn; key: string }) =>
      unwrap(createPost({ body: v.body, headers: idem(v) })),
    onSettled: () => invalidate(['feed'], ['profile']),
  });
}

export function useUpdatePost() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: {
      id: string;
      body: { caption?: string | null; visibility?: 'followers' | 'public'; show_macros?: boolean };
    }) => unwrap(updatePost({ path: { post_id: v.id }, body: v.body })),
    onSettled: () => invalidate(['feed'], ['profile'], ['post']),
  });
}

export function useDeletePost() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { id: string }) => unwrap(deletePost({ path: { post_id: v.id } })),
    onSettled: () => invalidate(['feed'], ['profile'], ['post']),
  });
}

/** Optimistic reaction toggle; the server counts are refetched afterwards. */
export function useReact() {
  const patch = usePatchPostInCache();
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { post: Post; kind: 'like' | 'yum' | 'want_to_cook' | null }) =>
      v.kind
        ? unwrap(react({ path: { post_id: v.post.id }, body: { kind: v.kind } }))
        : unwrap(unreact({ path: { post_id: v.post.id } })),
    onMutate: (v) => {
      const had = !!v.post.my_reaction;
      patch(v.post.id, (p) => ({
        ...p,
        my_reaction: v.kind,
        counts: {
          ...p.counts,
          reactions: p.counts.reactions + (v.kind && !had ? 1 : !v.kind && had ? -1 : 0),
        },
      }));
    },
    onError: (_e, v) => patch(v.post.id, () => v.post),
    onSettled: (_d, _e, v) => invalidate(['post', v.post.id]),
  });
}

export function useAddComment() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { postId: string; body: string; parentId?: string | null; key: string }) =>
      unwrap(
        createComment({
          path: { post_id: v.postId },
          body: { body: v.body, parent_id: v.parentId ?? null },
          headers: idem(v),
        }),
      ),
    onSettled: (_d, _e, v) => invalidate(['post', v.postId], ['feed']),
  });
}

export function useDeleteComment() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { id: string; postId: string }) =>
      unwrap(deleteComment({ path: { comment_id: v.id } })),
    onSettled: (_d, _e, v) => invalidate(['post', v.postId]),
  });
}

// ---- Graph: follow, block, mute -------------------------------------------------------------

export function useFollow() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { handle: string; on: boolean }) =>
      v.on
        ? unwrap(follow({ path: { handle: v.handle } }))
        : unwrap(unfollow({ path: { handle: v.handle } })),
    onSettled: (_d, _e, v) => invalidate(['profile', v.handle], ['feed']),
  });
}

export function useBlock() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { handle: string; on: boolean }) =>
      v.on
        ? unwrap(block({ path: { handle: v.handle } }))
        : unwrap(unblock({ path: { handle: v.handle } })),
    // Blocking hides content both ways (D-162): refresh everything community.
    onSettled: () => invalidate(),
  });
}

export function useMute() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { handle: string; on: boolean }) =>
      v.on
        ? unwrap(mute({ path: { handle: v.handle } }))
        : unwrap(unmute({ path: { handle: v.handle } })),
    onSettled: () => invalidate(),
  });
}

export function useBlocksAndMutes() {
  const userId = useAccountUserId();
  const blocks = useQuery({
    queryKey: c(userId, 'blocks'),
    queryFn: () => unwrap(listBlocks()),
    enabled: !!userId,
  });
  const mutes = useQuery({
    queryKey: c(userId, 'mutes'),
    queryFn: () => unwrap(listMutes()),
    enabled: !!userId,
  });
  return { blocks, mutes };
}

export function useRequests() {
  const userId = useAccountUserId();
  const follows = useQuery({
    queryKey: c(userId, 'follow-requests'),
    queryFn: () => unwrap(listFollowRequests()),
    enabled: !!userId,
  });
  const tags = useQuery({
    queryKey: c(userId, 'tag-requests'),
    queryFn: () => unwrap(listTagRequests()),
    enabled: !!userId,
  });
  return { follows, tags };
}

export function useDecideFollowRequest() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { handle: string; approve: boolean }) =>
      v.approve
        ? unwrap(approveFollowRequest({ path: { handle: v.handle } }))
        : unwrap(declineFollowRequest({ path: { handle: v.handle } })),
    onSettled: () => invalidate(['follow-requests'], ['my-profile']),
  });
}

export function useDecideTag() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { postId: string; accept: boolean }) =>
      v.accept
        ? unwrap(acceptTag({ path: { post_id: v.postId } }))
        : unwrap(declineTag({ path: { post_id: v.postId } })),
    onSettled: (_d, _e, v) => invalidate(['tag-requests'], ['post', v.postId], ['feed']),
  });
}

// ---- Search ---------------------------------------------------------------------------------

/** POST so search terms never appear in URLs or access logs. */
export function useCommunitySearch(q: string, acknowledged: boolean) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'search', q, acknowledged),
    queryFn: () => unwrap(searchCommunity({ body: { q, ack_interstitial: acknowledged } })),
    enabled: !!userId && q.trim().length >= 2,
    staleTime: 60_000,
  });
}

// ---- Reports and moderation -----------------------------------------------------------------

export function useReport() {
  return useMutation({
    mutationFn: (v: { body: ReportIn; key: string }) =>
      unwrap(createReport({ body: v.body, headers: idem(v) })),
  });
}

export function useMyCases() {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'moderation'),
    queryFn: () => unwrap(listMyModerationCases()),
    enabled: !!userId,
  });
}

export function useAppeal() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { caseId: string; body: string }) =>
      unwrap(appealModeration({ path: { case_id: v.caseId }, body: { body: v.body } })),
    onSettled: () => invalidate(['moderation']),
  });
}

// ---- Notifications inbox --------------------------------------------------------------------

export function useInbox() {
  const userId = useAccountUserId();
  const available = useCommunityAvailable();
  return useInfiniteQuery({
    queryKey: c(userId, 'inbox'),
    queryFn: ({ pageParam }) =>
      unwrap(listNotifications({ query: { cursor: pageParam ?? null, limit: 20 } })),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: !!userId && available,
  });
}

export function useMarkRead() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { ids: string[] | null }) =>
      unwrap(markNotificationsRead({ body: { ids: v.ids } })),
    onSettled: () => invalidate(['inbox']),
  });
}

export function useSocialPrefs() {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'social-prefs'),
    queryFn: () => unwrap(getSocialNotificationPreferences()),
    enabled: !!userId,
  });
}

export function useUpdateSocialPrefs() {
  const invalidate = useInvalidateCommunity();
  return useMutation({
    mutationFn: (v: { prefs: SocialPref[] }) =>
      unwrap(updateSocialNotificationPreferences({ body: v.prefs })),
    onSettled: () => invalidate(['social-prefs']),
  });
}

// ---- User recipes (UGC) ---------------------------------------------------------------------

export function useMyRecipes(enabled: boolean) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'ugc'),
    queryFn: () => unwrap(listMyUserRecipes()),
    enabled: !!userId && enabled,
  });
}

export function useUserRecipe(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: c(userId, 'ugc', id),
    queryFn: () => unwrap(getUserRecipe({ path: { recipe_id: id! } })),
    enabled: !!userId && !!id,
  });
}

export function useParseLines() {
  return useMutation({
    mutationFn: (v: { lines: string[] }) =>
      unwrap(parseIngredientLines({ body: { lines: v.lines } })),
  });
}

function useUgcMutation<V extends object, R>(fn: (v: V) => Promise<R>) {
  const invalidate = useInvalidateCommunity();
  return useMutation({ mutationFn: fn, onSettled: () => invalidate(['ugc']) });
}

export const useSaveUserRecipe = () =>
  useUgcMutation((v: { id?: string; body: RecipeIn; key: string }) =>
    v.id
      ? unwrap(updateUserRecipe({ path: { recipe_id: v.id }, body: v.body }))
      : unwrap(createUserRecipe({ body: v.body, headers: idem(v) })),
  );
export const useConfirmLine = () =>
  useUgcMutation(
    (v: {
      recipeId: string;
      lineId: string;
      ingredientId: string;
      amount: string | null;
      unit: string | null;
    }) =>
      unwrap(
        confirmIngredientLine({
          path: { recipe_id: v.recipeId, line_id: v.lineId },
          body: { ingredient_id: v.ingredientId, amount: v.amount, unit: v.unit as 'g' | null },
        }),
      ),
  );
export const useSetTier = () =>
  useUgcMutation((v: { recipeId: string; tier: 0 | 1 | 2 }) =>
    unwrap(setUserRecipeTier({ path: { recipe_id: v.recipeId }, body: { tier: v.tier } })),
  );
export const useRemix = () =>
  useUgcMutation((v: { recipeId: string; key: string }) =>
    unwrap(remixUserRecipe({ path: { recipe_id: v.recipeId }, headers: idem(v) })),
  );
export const useDeleteUserRecipe = () =>
  useUgcMutation((v: { recipeId: string }) =>
    unwrap(deleteUserRecipe({ path: { recipe_id: v.recipeId } })),
  );

// ---- Media pipeline -------------------------------------------------------------------------

export type MediaPurpose = 'avatar' | 'post' | 'recipe' | 'chat';

/**
 * Upload one photo through the media pipeline (D-130): create → PUT bytes → wait until it
 * has been checked. Resolves with the media id once `published` (or `clean` for private chat
 * photos, D-210/D-230); rejects with the final state ('blocked', 'failed', 'timeout')
 * otherwise. Photos are never shown to anyone before the server's checks pass.
 */
export async function uploadPhoto(
  purpose: MediaPurpose,
  bytes: Uint8Array,
  contentType: string,
  opts: { timeoutMs?: number; onState?: (s: string) => void } = {},
): Promise<string> {
  const created = await unwrap(
    createMediaUpload({
      body: { purpose, content_type: contentType, byte_size: bytes.byteLength },
    }),
  );
  const headers: Record<string, string> = { ...created.upload.headers };
  if (created.upload.auth === 'bearer' && accountsAvailable) {
    const { data } = await supabase.auth.getSession();
    if (data.session?.access_token) headers.Authorization = `Bearer ${data.session.access_token}`;
  }
  const url = created.upload.url.startsWith('http')
    ? created.upload.url
    : `${env.apiUrl}${created.upload.url}`;
  const put = await fetch(url, { method: 'PUT', headers, body: bytes as unknown as BodyInit });
  if (!put.ok) throw new Error(`upload_${put.status}`);
  opts.onState?.('processing');
  const deadline = Date.now() + (opts.timeoutMs ?? 60_000);
  while (Date.now() < deadline) {
    const media = await unwrap(getMedia({ path: { media_id: created.id } }));
    const state = uploadState(purpose, media.scan_state);
    if (state === 'done') return created.id;
    if (state === 'failed') throw new Error(media.scan_state);
    // Public purposes: 'clean' without publishing means it's waiting for review (D-091).
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error('timeout');
}

/** Public URL of a published media variant. */
export function publicMediaUrl(mediaId: string, size: number): string {
  return `${env.apiUrl}/v1/media/public/${mediaId}/${size}`;
}

export { qk };
