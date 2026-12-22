import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query';
import {
  acceptCircleInvite,
  addDishSlot,
  approveGuest,
  cancelGathering,
  claimDishSlot,
  createCircle,
  createCircleLink,
  createGathering,
  createGatheringLink,
  deleteCircle,
  getCircle,
  getCircleFeed,
  getGathering,
  inviteToCircle,
  inviteToGathering,
  listCircleMembers,
  listCircles,
  listDietaryNotes,
  listGatherings,
  redeemInvite,
  removeCircleMember,
  removeGuest,
  rsvpGathering,
  setCircleRole,
  setDietaryNote,
  deleteDietaryNote,
  unclaimDishSlot,
  updateGathering,
  type GatheringIn,
  type GatheringPatch,
  type SlotIn,
} from 'api-client';

import type { FeedPage } from '@/features/community-types';
import { newKey } from '@/lib/api';
import { unwrap } from '@/lib/api-error';
import { idempotencyHeaders } from '@/lib/idempotency';

import { useCommunityAvailable } from './community';
import { useSwitch } from './cycle2';
import { useAccountUserId } from './hooks';

/**
 * Circles and gatherings (spec 020). Both are hidden unless the community is available and
 * their own server switch is on; the server answers 404 `feature_disabled` otherwise.
 */
const k = (userId: string | null, ...rest: unknown[]) =>
  ['account', userId ?? 'none', 'community', ...rest] as const;
const idem = (vars: object) => idempotencyHeaders(vars, newKey);

export function useCirclesAvailable(): boolean {
  const community = useCommunityAvailable();
  const on = useSwitch('social.circles.enabled');
  return community && on;
}

export function useGatheringsAvailable(): boolean {
  const community = useCommunityAvailable();
  const on = useSwitch('social.gatherings.enabled');
  return community && on;
}

function useInvalidate() {
  const userId = useAccountUserId();
  const qc = useQueryClient();
  return (...parts: unknown[][]) =>
    Promise.all(
      parts.map((p) => qc.invalidateQueries({ queryKey: k(userId, ...p) as unknown as QueryKey })),
    );
}

// ---- circles -------------------------------------------------------------------------------

export function useCircles() {
  const userId = useAccountUserId();
  const on = useCirclesAvailable();
  return useQuery({
    queryKey: k(userId, 'circles'),
    queryFn: () => unwrap(listCircles()),
    enabled: !!userId && on,
  });
}

export function useCircle(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: k(userId, 'circles', id),
    queryFn: () => unwrap(getCircle({ path: { circle_id: id! } })),
    enabled: !!userId && !!id,
  });
}

export function useCircleMembers(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: k(userId, 'circles', id, 'members'),
    queryFn: () => unwrap(listCircleMembers({ path: { circle_id: id! } })),
    enabled: !!userId && !!id,
  });
}

export function useCircleFeed(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: k(userId, 'circles', id, 'feed'),
    queryFn: () =>
      unwrap(
        getCircleFeed({ path: { circle_id: id! }, query: { limit: 30 } }),
      ) as Promise<unknown> as Promise<FeedPage>,
    enabled: !!userId && !!id,
  });
}

export function useCreateCircle() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: { name: string; description: string | null; key: string }) =>
      unwrap(
        createCircle({ body: { name: v.name, description: v.description }, headers: idem(v) }),
      ),
    onSettled: () => invalidate(['circles']),
  });
}

export function useCircleActions(id: string) {
  const invalidate = useInvalidate();
  const done = () => invalidate(['circles'], ['feed']);
  return {
    invite: useMutation({
      mutationFn: (v: { userIds: string[]; key: string }) =>
        unwrap(
          inviteToCircle({
            path: { circle_id: id },
            body: { user_ids: v.userIds },
            headers: idem(v),
          }),
        ),
      onSettled: done,
    }),
    link: useMutation({
      mutationFn: (v: { key: string }) =>
        unwrap(createCircleLink({ path: { circle_id: id }, headers: idem(v) })),
    }),
    join: useMutation({
      mutationFn: (v: { key: string }) =>
        unwrap(acceptCircleInvite({ path: { circle_id: id }, headers: idem(v) })),
      onSettled: done,
    }),
    remove: useMutation({
      mutationFn: (userId: string) =>
        unwrap(removeCircleMember({ path: { circle_id: id, user_id: userId } })),
      onSettled: done,
    }),
    role: useMutation({
      mutationFn: (v: { userId: string; role: 'admin' | 'member' }) =>
        unwrap(
          setCircleRole({ path: { circle_id: id, user_id: v.userId }, body: { role: v.role } }),
        ),
      onSettled: done,
    }),
    destroy: useMutation({
      mutationFn: () => unwrap(deleteCircle({ path: { circle_id: id } })),
      onSettled: done,
    }),
  };
}

export function useRedeemInvite() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: { token: string; key: string }) =>
      unwrap(redeemInvite({ body: { token: v.token }, headers: idem(v) })),
    onSettled: () => invalidate(['circles'], ['gatherings']),
  });
}

// ---- gatherings ----------------------------------------------------------------------------

export function useGatherings() {
  const userId = useAccountUserId();
  const on = useGatheringsAvailable();
  return useQuery({
    queryKey: k(userId, 'gatherings'),
    queryFn: () => unwrap(listGatherings()),
    enabled: !!userId && on,
  });
}

export function useGathering(id: string | undefined) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: k(userId, 'gatherings', id),
    queryFn: () => unwrap(getGathering({ path: { gathering_id: id! } })),
    enabled: !!userId && !!id,
  });
}

export function useDietaryNotes(id: string | undefined, isHost: boolean) {
  const userId = useAccountUserId();
  return useQuery({
    queryKey: k(userId, 'gatherings', id, 'notes'),
    queryFn: () => unwrap(listDietaryNotes({ path: { gathering_id: id! } })),
    enabled: !!userId && !!id && isHost,
  });
}

export function useCreateGathering() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: { body: GatheringIn; key: string }) =>
      unwrap(createGathering({ body: v.body, headers: idem(v) })) as Promise<{ id: string }>,
    onSettled: () => invalidate(['gatherings']),
  });
}

export function useGatheringActions(id: string) {
  const invalidate = useInvalidate();
  const done = () => invalidate(['gatherings']);
  const path = { gathering_id: id };
  return {
    rsvp: useMutation({
      mutationFn: (rsvp: 'going' | 'maybe' | 'declined') =>
        unwrap(rsvpGathering({ path, body: { rsvp } })),
      onSettled: done,
    }),
    approve: useMutation({
      mutationFn: (userId: string) => unwrap(approveGuest({ path: { ...path, user_id: userId } })),
      onSettled: done,
    }),
    remove: useMutation({
      mutationFn: (userId: string) => unwrap(removeGuest({ path: { ...path, user_id: userId } })),
      onSettled: done,
    }),
    invite: useMutation({
      mutationFn: (v: { userIds: string[]; key: string }) =>
        unwrap(inviteToGathering({ path, body: { user_ids: v.userIds }, headers: idem(v) })),
      onSettled: done,
    }),
    link: useMutation({
      mutationFn: (v: { key: string }) => unwrap(createGatheringLink({ path, headers: idem(v) })),
    }),
    update: useMutation({
      mutationFn: (body: GatheringPatch) => unwrap(updateGathering({ path, body })),
      onSettled: done,
    }),
    cancel: useMutation({
      mutationFn: (v: { key: string }) => unwrap(cancelGathering({ path, headers: idem(v) })),
      onSettled: done,
    }),
    note: useMutation({
      mutationFn: async (note: string | null): Promise<void> => {
        if (note) await unwrap(setDietaryNote({ path, body: { note } }));
        else await unwrap(deleteDietaryNote({ path }));
      },
      onSettled: done,
    }),
    addSlot: useMutation({
      mutationFn: (v: { body: SlotIn; key: string }) =>
        unwrap(addDishSlot({ path, body: v.body, headers: idem(v) })),
      onSettled: done,
    }),
    claim: useMutation({
      mutationFn: (v: { slotId: string; key: string }) =>
        unwrap(claimDishSlot({ path: { ...path, slot_id: v.slotId }, body: {}, headers: idem(v) })),
      onSettled: done,
    }),
    unclaim: useMutation({
      mutationFn: (slotId: string) =>
        unwrap(unclaimDishSlot({ path: { ...path, slot_id: slotId } })),
      onSettled: done,
    }),
  };
}
