"""Public identity and the social graph (E12-T01, E12-T02; gap 9, D-061).

- A public profile exists only when its owner creates one; household users without one are
  never discoverable.
- Handles: lowercase `[a-z0-9_.]{3,24}`, unique case-insensitively (citext), reserved and
  confusable names refused with a neutral message, one change per 30 days, and a released handle
  is held for its previous owner for 14 days (T30).
- Private accounts approve follow requests. Blocks remove follows both ways in one transaction
  and hide each side's content from the other (T40). Mutes are one-way and invisible.
"""

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import emit, utcnow
from cookcircle_api.social import schemas as s
from cookcircle_api.social.common import (
    HANDLE_FORMAT,
    NEUTRAL_UNAVAILABLE,
    Attested,
    SocialOn,
    SocialWrite,
    blocked_between,
    decode_cursor,
    encode_cursor,
    handle_problem,
    my_profile,
    normalize_handle,
    profile_by_handle,
)
from cookcircle_api.social.service import load_posts

router = APIRouter(prefix="/v1", tags=["social"], dependencies=[SocialOn])

HANDLE_CHANGE_EVERY = timedelta(days=30)
HANDLE_HOLD = timedelta(days=14)


def _unavailable(problem: str) -> ApiError:
    if problem == "invalid_format":
        return ApiError(422, "invalid_handle", HANDLE_FORMAT)
    return ApiError(409, "handle_unavailable", NEUTRAL_UNAVAILABLE)


async def _avatar_ok(ctx: CtxDep, media_id: uuid.UUID | None) -> None:
    if media_id is None:
        return
    ok = (
        await ctx.session.execute(
            text(
                "select 1 from app.media_assets where id = :m and owner_user_id = :u and scan_state = 'published'"
            ),
            {"m": media_id, "u": ctx.user_id},
        )
    ).first()
    if ok is None:
        raise ApiError(422, "invalid_media", "Use one of your own published photos")


async def _my_profile_out(ctx: CtxDep) -> s.MyPublicProfileOut:
    row = (
        await ctx.session.execute(
            text(
                "select handle::text as handle, display_name, bio, avatar_media_id, is_private, verified_kind,"
                " handle_changed_at, created_at from app.public_profiles where user_id = :u"
            ),
            {"u": ctx.user_id},
        )
    ).first()
    if row is None:
        raise ApiError(404, "not_found", "You haven't created a public profile")
    next_change = row.handle_changed_at + HANDLE_CHANGE_EVERY if row.handle_changed_at else None
    return s.MyPublicProfileOut(
        handle=row.handle,
        display_name=row.display_name,
        bio=row.bio,
        avatar_media_id=row.avatar_media_id,
        is_private=row.is_private,
        verified_kind=row.verified_kind,
        handle_change_available_at=next_change if next_change and next_change > utcnow() else None,
        created_at=row.created_at,
    )


@router.get("/public-profiles/handle-availability", operation_id="checkHandle")
async def check_handle(ctx: CtxDep, handle: Annotated[str, Query(max_length=40)]) -> s.HandleAvailability:
    """Neutral answer: a reserved, taken or held handle reads the same as any unavailable one."""
    h = normalize_handle(handle)
    problem = await handle_problem(ctx.session, h)
    message = (
        None if problem is None else (HANDLE_FORMAT if problem == "invalid_format" else NEUTRAL_UNAVAILABLE)
    )
    return s.HandleAvailability(handle=h, available=problem is None, message=message)


@router.get("/me/public-profile", operation_id="getMyPublicProfile")
async def get_my_public_profile(ctx: CtxDep) -> s.MyPublicProfileOut:
    return await _my_profile_out(ctx)


@router.post("/me/public-profile", operation_id="createPublicProfile", status_code=201)
async def create_public_profile(ctx: CtxDep, body: s.PublicProfileIn) -> s.MyPublicProfileOut:
    """Opt in to the community. Nothing from the household or diary is copied into the profile."""
    handle = normalize_handle(body.handle)
    problem = await handle_problem(ctx.session, handle)
    if problem:
        raise _unavailable(problem)
    await _avatar_ok(ctx, body.avatar_media_id)
    try:
        async with ctx.session.begin_nested():
            await ctx.session.execute(
                text(
                    "insert into app.public_profiles (user_id, handle, display_name, bio, avatar_media_id, is_private)"
                    " values (:u, :h, :d, :b, :a, :p)"
                ),
                {
                    "u": ctx.user_id,
                    "h": handle,
                    "d": body.display_name.strip(),
                    "b": body.bio,
                    "a": body.avatar_media_id,
                    "p": body.is_private,
                },
            )
    except IntegrityError as exc:
        exists = (
            await ctx.session.execute(
                text("select 1 from app.public_profiles where user_id = :u"), {"u": ctx.user_id}
            )
        ).first()
        if exists:
            raise ApiError(409, "profile_exists", "You already have a public profile") from exc
        raise _unavailable("unavailable") from exc
    await ctx.session.execute(
        text("delete from app.handle_holds where user_id = :u and handle::text = :h"),
        {"u": ctx.user_id, "h": handle},
    )
    return await _my_profile_out(ctx)


@router.patch("/me/public-profile", operation_id="updatePublicProfile")
async def update_public_profile(ctx: CtxDep, body: s.PublicProfilePatch) -> s.MyPublicProfileOut:
    current = (
        await ctx.session.execute(
            text(
                "select handle::text as handle, handle_changed_at, is_private from app.public_profiles"
                " where user_id = :u for update"
            ),
            {"u": ctx.user_id},
        )
    ).first()
    if current is None:
        raise ApiError(404, "not_found", "You haven't created a public profile")
    fields = body.model_fields_set
    sets: dict[str, object] = {}
    if body.handle is not None and normalize_handle(body.handle) != current.handle:
        new = normalize_handle(body.handle)
        if current.handle_changed_at and current.handle_changed_at + HANDLE_CHANGE_EVERY > utcnow():
            raise ApiError(
                409,
                "handle_change_too_soon",
                "You can change your handle once every 30 days",
                extra={"next_change_at": (current.handle_changed_at + HANDLE_CHANGE_EVERY).isoformat()},
            )
        problem = await handle_problem(ctx.session, new)
        if problem:
            raise _unavailable(problem)
        sets["handle"] = new
        sets["handle_changed_at"] = utcnow()
        # The old handle stays reserved for this user for 14 days (anti-hijacking, gap 9).
        await ctx.session.execute(
            text(
                "insert into app.handle_holds (handle, user_id, held_until) values (:h, :u, :t)"
                " on conflict (handle) do nothing"
            ),
            {"h": current.handle, "u": ctx.user_id, "t": utcnow() + HANDLE_HOLD},
        )
    if body.display_name is not None:
        sets["display_name"] = body.display_name.strip()
    if "bio" in fields:
        sets["bio"] = body.bio
    if "avatar_media_id" in fields:
        await _avatar_ok(ctx, body.avatar_media_id)
        sets["avatar_media_id"] = body.avatar_media_id
    if body.is_private is not None:
        sets["is_private"] = body.is_private
    if sets:
        assignments = ", ".join(f"{k} = :{k}" for k in sets)
        # Column names come from the fixed set above, never from the request.
        sql = f"update app.public_profiles set {assignments}, updated_at = now() where user_id = :u"  # noqa: S608
        try:
            async with ctx.session.begin_nested():
                await ctx.session.execute(text(sql), {**sets, "u": ctx.user_id})
        except IntegrityError as exc:
            raise _unavailable("unavailable") from exc
    if current.is_private and body.is_private is False:
        # Going public approves everyone who asked.
        pending = (
            (
                await ctx.session.execute(
                    text(
                        "select requester_id from app.follow_requests where target_id = :u and status = 'pending'"
                    ),
                    {"u": ctx.user_id},
                )
            )
            .scalars()
            .all()
        )
        for requester in pending:
            await _approve(ctx, requester)
    return await _my_profile_out(ctx)


@router.delete("/me/public-profile", operation_id="deletePublicProfile", status_code=204)
async def delete_public_profile(ctx: CtxDep) -> Response:
    """Leave the community: the profile and its follows go; the handle is held for 14 days."""
    row = await my_profile(ctx.session, ctx.user_id)
    await ctx.session.execute(
        text("delete from app.handle_holds where user_id = :u and handle::text = :h"),
        {"h": row.handle, "u": ctx.user_id},
    )
    await ctx.session.execute(
        text(
            "insert into app.handle_holds (handle, user_id, held_until) values (:h, :u, :t)"
            " on conflict (handle) do nothing"
        ),
        {"h": row.handle, "u": ctx.user_id, "t": utcnow() + HANDLE_HOLD},
    )
    for sql in (
        "delete from app.follows where follower_id = :u or followee_id = :u",
        "delete from app.follow_requests where requester_id = :u or target_id = :u",
        "delete from app.public_profiles where user_id = :u",
    ):
        await ctx.session.execute(text(sql), {"u": ctx.user_id})
    return Response(status_code=204)


async def _relationship(ctx: CtxDep, other: uuid.UUID) -> s.Relationship:
    me = ctx.user_id
    row = (
        await ctx.session.execute(
            text(
                "select exists (select 1 from app.follows where follower_id = :me and followee_id = :o) as following,"
                " exists (select 1 from app.follows where follower_id = :o and followee_id = :me) as follows_me,"
                " exists (select 1 from app.follow_requests where requester_id = :me and target_id = :o"
                "   and status = 'pending') as requested,"
                " exists (select 1 from app.blocks where blocker_id = :me and blocked_id = :o) as blocked,"
                " exists (select 1 from app.mutes where muter_id = :me and muted_id = :o) as muted"
            ),
            {"me": me, "o": other},
        )
    ).one()
    return s.Relationship(
        is_me=other == me,
        following=row.following,
        follow_requested=row.requested,
        follows_me=row.follows_me,
        blocked=row.blocked,
        muted=row.muted,
    )


@router.get("/profiles/{handle}", operation_id="getProfile")
async def get_profile(ctx: CtxDep, handle: str) -> s.ProfileOut:
    p = await profile_by_handle(ctx.session, handle)
    rel = await _relationship(ctx, p.user_id)
    counts = (await ctx.session.execute(text("select * from app.follow_counts(:u)"), {"u": p.user_id})).one()
    posts_visible = not rel.blocked and (rel.is_me or rel.following or not p.is_private)
    posts = None
    if posts_visible:
        posts = (
            await ctx.session.execute(
                text(
                    "select count(*) from app.public_activities where author_id = :u and status = 'active'"
                    " and (author_id = :me or not app.is_content_held('post', id))"
                ),
                {"u": p.user_id, "me": ctx.user_id},
            )
        ).scalar_one()
    return s.ProfileOut(
        id=p.user_id,
        handle=p.handle,
        display_name=p.display_name,
        bio=p.bio,
        avatar_media_id=p.avatar_media_id,
        is_private=p.is_private,
        verified_kind=p.verified_kind,
        followers=counts.followers,
        following=counts.following,
        posts=posts,
        posts_visible=posts_visible,
        relationship=rel,
    )


@router.get("/profiles/{handle}/posts", operation_id="getProfilePosts")
async def get_profile_posts(
    ctx: CtxDep,
    handle: str,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> s.FeedOut:
    p = await profile_by_handle(ctx.session, handle)
    if await blocked_between(ctx.session, p.user_id, ctx.user_id):
        return s.FeedOut(items=[], next_cursor=None)
    c_at, c_id = decode_cursor(cursor)
    rows = (
        await ctx.session.execute(
            text(
                "select a.id, a.created_at from app.public_activities a where a.author_id = :u"
                " and a.status = 'active' and (a.author_id = :me or not app.is_content_held('post', a.id))"
                " and (cast(:c_at as timestamptz) is null or (a.created_at, a.id) < (:c_at, :c_id))"
                " order by a.created_at desc, a.id desc limit :n"
            ),
            {"u": p.user_id, "me": ctx.user_id, "c_at": c_at, "c_id": c_id, "n": limit + 1},
        )
    ).all()
    page = rows[:limit]
    items = await load_posts(ctx.session, ctx.user_id, [r.id for r in page])
    nxt = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return s.FeedOut(items=items, next_cursor=nxt)


async def _pair_lock(ctx: CtxDep, other: uuid.UUID) -> None:
    """Serialise follow/block changes for one pair (T40 follow-then-block race)."""
    a, b = sorted([str(ctx.user_id), str(other)])
    await ctx.session.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"{a}:{b}"}
    )


async def _target(ctx: CtxDep, handle: str) -> uuid.UUID:
    p = await profile_by_handle(ctx.session, handle)
    if p.user_id == ctx.user_id:
        raise ApiError(422, "not_yourself", "You can't do that to your own profile")
    return uuid.UUID(str(p.user_id))


@router.put("/follows/{handle}", operation_id="follow", dependencies=[Attested, SocialWrite])
async def follow(ctx: CtxDep, handle: str) -> s.FollowOut:
    await my_profile(ctx.session, ctx.user_id)
    p = await profile_by_handle(ctx.session, handle)
    if p.user_id == ctx.user_id:
        raise ApiError(422, "not_yourself", "You can't follow yourself")
    await _pair_lock(ctx, p.user_id)
    if await blocked_between(ctx.session, p.user_id, ctx.user_id):
        raise ApiError(404, "not_found", "Profile not found")
    already = (
        await ctx.session.execute(
            text("select 1 from app.follows where follower_id = :me and followee_id = :o"),
            {"me": ctx.user_id, "o": p.user_id},
        )
    ).first()
    if already:
        return s.FollowOut(status="following")
    if p.is_private:
        await ctx.session.execute(
            text(
                "insert into app.follow_requests (requester_id, target_id) values (:me, :o)"
                " on conflict (requester_id, target_id) do update set status = 'pending', created_at = now(),"
                " decided_at = null where app.follow_requests.status <> 'pending'"
            ),
            {"me": ctx.user_id, "o": p.user_id},
        )
        await emit(
            ctx.session,
            "social.follow_requested",
            {"actor_id": str(ctx.user_id), "target_id": str(p.user_id)},
        )
        return s.FollowOut(status="requested")
    await ctx.session.execute(
        text("insert into app.follows (follower_id, followee_id) values (:me, :o) on conflict do nothing"),
        {"me": ctx.user_id, "o": p.user_id},
    )
    await emit(ctx.session, "social.followed", {"actor_id": str(ctx.user_id), "target_id": str(p.user_id)})
    return s.FollowOut(status="following")


@router.delete("/follows/{handle}", operation_id="unfollow")
async def unfollow(ctx: CtxDep, handle: str) -> s.FollowOut:
    other = await _target(ctx, handle)
    await ctx.session.execute(
        text("delete from app.follows where follower_id = :me and followee_id = :o"),
        {"me": ctx.user_id, "o": other},
    )
    await ctx.session.execute(
        text("delete from app.follow_requests where requester_id = :me and target_id = :o"),
        {"me": ctx.user_id, "o": other},
    )
    return s.FollowOut(status="not_following")


@router.delete("/followers/{handle}", operation_id="removeFollower", status_code=204)
async def remove_follower(ctx: CtxDep, handle: str) -> Response:
    other = await _target(ctx, handle)
    await ctx.session.execute(
        text("delete from app.follows where follower_id = :o and followee_id = :me"),
        {"me": ctx.user_id, "o": other},
    )
    return Response(status_code=204)


@router.get("/me/follow-requests", operation_id="listFollowRequests")
async def list_follow_requests(ctx: CtxDep) -> list[s.FollowRequestOut]:
    rows = (
        await ctx.session.execute(
            text(
                "select p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind, p.is_private,"
                " r.created_at from app.follow_requests r join app.public_profiles p on p.user_id = r.requester_id"
                " where r.target_id = :me and r.status = 'pending' order by r.created_at desc"
            ),
            {"me": ctx.user_id},
        )
    ).all()
    return [
        s.FollowRequestOut(
            requester=s.ProfileCard(
                handle=r.handle,
                display_name=r.display_name,
                avatar_media_id=r.avatar_media_id,
                verified_kind=r.verified_kind,
                is_private=r.is_private,
            ),
            created_at=r.created_at,
        )
        for r in rows
    ]


async def _approve(ctx: CtxDep, requester: uuid.UUID) -> bool:
    # Insert first: the follows policy accepts the row only while the request is still pending.
    inserted = (
        await ctx.session.execute(
            text(
                "insert into app.follows (follower_id, followee_id)"
                " select :r, :me where exists (select 1 from app.follow_requests where requester_id = :r"
                "   and target_id = :me and status = 'pending')"
                " and not app.is_blocked_between(:r, :me) on conflict do nothing"
            ),
            {"r": requester, "me": ctx.user_id},
        )
    ).rowcount  # type: ignore[attr-defined]
    await ctx.session.execute(
        text(
            "update app.follow_requests set status = 'approved', decided_at = now()"
            " where requester_id = :r and target_id = :me and status = 'pending'"
        ),
        {"r": requester, "me": ctx.user_id},
    )
    return bool(inserted)


@router.post("/me/follow-requests/{handle}/approve", operation_id="approveFollowRequest", status_code=204)
async def approve_follow_request(ctx: CtxDep, handle: str) -> Response:
    other = await _target(ctx, handle)
    await _pair_lock(ctx, other)
    if not await _approve(ctx, other):
        raise ApiError(404, "not_found", "Follow request not found")
    return Response(status_code=204)


@router.post("/me/follow-requests/{handle}/decline", operation_id="declineFollowRequest", status_code=204)
async def decline_follow_request(ctx: CtxDep, handle: str) -> Response:
    other = await _target(ctx, handle)
    result = await ctx.session.execute(
        text(
            "update app.follow_requests set status = 'declined', decided_at = now()"
            " where requester_id = :r and target_id = :me and status = 'pending'"
        ),
        {"r": other, "me": ctx.user_id},
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise ApiError(404, "not_found", "Follow request not found")
    return Response(status_code=204)


async def _cards(ctx: CtxDep, sql: str) -> list[s.ProfileCard]:
    rows = (await ctx.session.execute(text(sql), {"me": ctx.user_id})).all()
    return [
        s.ProfileCard(
            handle=r.handle,
            display_name=r.display_name,
            avatar_media_id=r.avatar_media_id,
            verified_kind=r.verified_kind,
            is_private=r.is_private,
        )
        for r in rows
    ]


@router.put("/blocks/{handle}", operation_id="block", status_code=204, dependencies=[SocialWrite])
async def block(ctx: CtxDep, handle: str) -> Response:
    """Removes follows and requests in both directions, in this one transaction (D-061)."""
    other = await _target(ctx, handle)
    await _pair_lock(ctx, other)
    for sql in (
        "delete from app.follows where (follower_id = :me and followee_id = :o)"
        " or (follower_id = :o and followee_id = :me)",
        "delete from app.follow_requests where (requester_id = :me and target_id = :o)"
        " or (requester_id = :o and target_id = :me)",
        "insert into app.blocks (blocker_id, blocked_id) values (:me, :o) on conflict do nothing",
    ):
        await ctx.session.execute(text(sql), {"me": ctx.user_id, "o": other})
    # A block ends the direct conversation for both sides (D-071).
    await ctx.session.execute(
        text(
            "update app.conversations set ended_at = now() where kind = 'direct' and ended_at is null"
            " and direct_key = :k"
        ),
        {"k": ":".join(sorted([str(ctx.user_id), str(other)]))},
    )
    return Response(status_code=204)


@router.delete("/blocks/{handle}", operation_id="unblock", status_code=204)
async def unblock(ctx: CtxDep, handle: str) -> Response:
    other = await _target(ctx, handle)
    await ctx.session.execute(
        text("delete from app.blocks where blocker_id = :me and blocked_id = :o"),
        {"me": ctx.user_id, "o": other},
    )
    return Response(status_code=204)


@router.get("/me/blocks", operation_id="listBlocks")
async def list_blocks(ctx: CtxDep) -> list[s.ProfileCard]:
    return await _cards(
        ctx,
        "select p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind, p.is_private"
        " from app.blocks b join app.public_profiles p on p.user_id = b.blocked_id"
        " where b.blocker_id = :me order by b.created_at desc",
    )


@router.put("/mutes/{handle}", operation_id="mute", status_code=204, dependencies=[SocialWrite])
async def mute(ctx: CtxDep, handle: str) -> Response:
    other = await _target(ctx, handle)
    await ctx.session.execute(
        text("insert into app.mutes (muter_id, muted_id) values (:me, :o) on conflict do nothing"),
        {"me": ctx.user_id, "o": other},
    )
    return Response(status_code=204)


@router.delete("/mutes/{handle}", operation_id="unmute", status_code=204)
async def unmute(ctx: CtxDep, handle: str) -> Response:
    other = await _target(ctx, handle)
    await ctx.session.execute(
        text("delete from app.mutes where muter_id = :me and muted_id = :o"), {"me": ctx.user_id, "o": other}
    )
    return Response(status_code=204)


@router.get("/me/mutes", operation_id="listMutes")
async def list_mutes(ctx: CtxDep) -> list[s.ProfileCard]:
    return await _cards(
        ctx,
        "select p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind, p.is_private"
        " from app.mutes m join app.public_profiles p on p.user_id = m.muted_id"
        " where m.muter_id = :me order by m.created_at desc",
    )
