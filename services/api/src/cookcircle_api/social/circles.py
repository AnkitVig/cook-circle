"""Private circles: invite-only groups with their own feed (spec 020 US2; PRD FR-15; D-243).

- Behind `social.enabled` + `social.circles.enabled` (default off).
- Membership is `invited` → `active`. Owners and admins invite people who follow them
  ("Friends", R1); invitees accept or decline. Links (`invites.py`) join directly.
- Leaving or removal deletes the membership row, and RLS stops every read at once (T56).
- Only the owner changes roles; ownership doesn't move in this release (DB trigger).
- Members see each other except across a block. Names hit the diet-safety watch list.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import emit
from cookcircle_api.moderation import watchlist
from cookcircle_api.social import circle_schemas as cs
from cookcircle_api.social import schemas as s
from cookcircle_api.social.common import (
    Attested,
    CirclesOn,
    SocialWrite,
    decode_cursor,
    encode_cursor,
    my_profile,
)
from cookcircle_api.social.invites import create_link
from cookcircle_api.social.service import author_out, load_posts

router = APIRouter(prefix="/v1/circles", tags=["circles"], dependencies=[CirclesOn])


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Circle not found")


def _check_text(*texts: str | None) -> None:
    if watchlist.matches(*texts):
        raise ApiError(422, "name_not_allowed", "Please choose a different name or description")


CIRCLE_SQL = """
select c.id, c.name, c.description, c.member_cap, c.created_at,
       (select count(*) from app.circle_members m where m.circle_id = c.id and m.state = 'active') as member_count,
       me.role as my_role, me.state as my_state
from app.circles c
left join app.circle_members me on me.circle_id = c.id and me.user_id = :me
where c.id = any(:ids) and c.deleted_at is null
"""


async def circles_out(ctx: CtxDep, ids: list[uuid.UUID]) -> list[cs.CircleOut]:
    if not ids:
        return []
    rows = {
        r.id: r for r in (await ctx.session.execute(text(CIRCLE_SQL), {"ids": ids, "me": ctx.user_id})).all()
    }
    return [
        cs.CircleOut(
            id=r.id,
            name=r.name,
            description=r.description,
            member_count=r.member_count,
            member_cap=r.member_cap,
            my_role=r.my_role if r.my_state == "active" else None,
            my_state=r.my_state,
            created_at=r.created_at,
        )
        for cid in ids
        if (r := rows.get(cid)) is not None
    ]


async def circle_or_404(ctx: CtxDep, circle_id: uuid.UUID) -> cs.CircleOut:
    found = await circles_out(ctx, [circle_id])
    if not found:
        raise _not_found()
    return found[0]


async def require_role(ctx: CtxDep, circle_id: uuid.UUID, *roles: str) -> str:
    role = (await ctx.session.execute(text("select app.circle_role(:c)"), {"c": circle_id})).scalar_one()
    if role is None:
        raise _not_found()
    if roles and role not in roles:
        raise ApiError(403, "circle_role_required", "Only the circle's owner or admins can do that")
    return str(role)


@router.post("", operation_id="createCircle", status_code=201, dependencies=[Attested, SocialWrite])
async def create_circle(ctx: CtxDep, body: cs.CircleIn) -> cs.CircleOut:
    await my_profile(ctx.session, ctx.user_id)
    name = body.name.strip()
    description = (body.description or "").strip() or None
    _check_text(name, description)
    cid = uuid.uuid4()
    await ctx.session.execute(
        text("insert into app.circles (id, name, description, owner_id) values (:id, :n, :d, :me)"),
        {"id": cid, "n": name, "d": description, "me": ctx.user_id},
    )
    await ctx.session.execute(
        text(
            "insert into app.circle_members (circle_id, user_id, role, state, joined_at)"
            " values (:c, :me, 'owner', 'active', now())"
        ),
        {"c": cid, "me": ctx.user_id},
    )
    return await circle_or_404(ctx, cid)


@router.get("", operation_id="listCircles")
async def list_circles(ctx: CtxDep) -> cs.CircleList:
    rows = (
        await ctx.session.execute(
            text(
                "select m.circle_id, m.state from app.circle_members m join app.circles c on c.id = m.circle_id"
                " where m.user_id = :me and c.deleted_at is null order by c.name, c.id"
            ),
            {"me": ctx.user_id},
        )
    ).all()
    active = [r.circle_id for r in rows if r.state == "active"]
    invited = [r.circle_id for r in rows if r.state == "invited"]
    return cs.CircleList(circles=await circles_out(ctx, active), invitations=await circles_out(ctx, invited))


@router.get("/{circle_id}", operation_id="getCircle")
async def get_circle(ctx: CtxDep, circle_id: uuid.UUID) -> cs.CircleOut:
    return await circle_or_404(ctx, circle_id)


@router.patch("/{circle_id}", operation_id="updateCircle", dependencies=[SocialWrite])
async def update_circle(ctx: CtxDep, circle_id: uuid.UUID, body: cs.CirclePatch) -> cs.CircleOut:
    await require_role(ctx, circle_id, "owner", "admin")
    sets: dict[str, Any] = {}
    if body.name is not None:
        sets["name"] = body.name.strip()
    if "description" in body.model_fields_set:
        sets["description"] = (body.description or "").strip() or None
    _check_text(*[v for v in sets.values() if isinstance(v, str)])
    if sets:
        assignments = ", ".join(f"{k} = :{k}" for k in sets)
        await ctx.session.execute(
            text(f"update app.circles set {assignments} where id = :c"),  # noqa: S608
            {**sets, "c": circle_id},
        )
    return await circle_or_404(ctx, circle_id)


@router.delete("/{circle_id}", operation_id="deleteCircle", status_code=204)
async def delete_circle(ctx: CtxDep, circle_id: uuid.UUID) -> Response:
    await require_role(ctx, circle_id, "owner")
    await ctx.session.execute(
        text("update app.circles set deleted_at = now() where id = :c and deleted_at is null"),
        {"c": circle_id},
    )
    return Response(status_code=204)


@router.get("/{circle_id}/members", operation_id="listCircleMembers")
async def list_members(ctx: CtxDep, circle_id: uuid.UUID) -> list[cs.CircleMemberOut]:
    await require_role(ctx, circle_id)
    rows = (
        await ctx.session.execute(
            text(
                "select m.user_id, m.role, m.joined_at, p.handle::text as handle, p.display_name,"
                " p.avatar_media_id, p.verified_kind"
                " from app.circle_members m join app.public_profiles p on p.user_id = m.user_id"
                " where m.circle_id = :c and m.state = 'active'"
                "   and (m.user_id = :me or not app.is_blocked_between(m.user_id, :me))"
                " order by case m.role when 'owner' then 0 when 'admin' then 1 else 2 end, p.display_name, m.user_id"
            ),
            {"c": circle_id, "me": ctx.user_id},
        )
    ).all()
    return [
        cs.CircleMemberOut(author=author_out(r), user_id=r.user_id, role=r.role, joined_at=r.joined_at)
        for r in rows
    ]


@router.post("/{circle_id}/members", operation_id="inviteToCircle", dependencies=[Attested, SocialWrite])
async def invite_members(ctx: CtxDep, circle_id: uuid.UUID, body: cs.UserIdsIn) -> cs.CircleOut:
    """Invite people who follow you (Friends). They join after accepting."""
    await require_role(ctx, circle_id, "owner", "admin")
    circle = await circle_or_404(ctx, circle_id)
    pending = (
        await ctx.session.execute(
            text("select count(*) from app.circle_members where circle_id = :c"), {"c": circle_id}
        )
    ).scalar_one()
    invitees = [u for u in dict.fromkeys(body.user_ids) if u != ctx.user_id]
    if pending + len(invitees) > circle.member_cap:
        raise ApiError(409, "circle_full", "This circle is full")
    for uid in invitees:
        friend = (
            await ctx.session.execute(
                text(
                    "select exists (select 1 from app.follows f where f.follower_id = :u and f.followee_id = :me)"
                    " and not app.is_blocked_between(:u, :me)"
                    " and not app.is_blocked_between(:u, (select owner_id from app.circles where id = :c))"
                    " and exists (select 1 from app.public_profiles where user_id = :u)"
                ),
                {"u": uid, "me": ctx.user_id, "c": circle_id},
            )
        ).scalar_one()
        if not friend:
            raise ApiError(422, "not_a_friend", "You can invite people who follow you")
        inserted = (
            await ctx.session.execute(
                text(
                    "insert into app.circle_members (circle_id, user_id, role, state, invited_by)"
                    " values (:c, :u, 'member', 'invited', :me) on conflict do nothing returning user_id"
                ),
                {"c": circle_id, "u": uid, "me": ctx.user_id},
            )
        ).first()
        if inserted is not None:
            await emit(
                ctx.session,
                "social.circle_invited",
                {"circle_id": str(circle_id), "actor_id": str(ctx.user_id), "target_id": str(uid)},
            )
    return await circle_or_404(ctx, circle_id)


@router.post("/{circle_id}/join", operation_id="acceptCircleInvite", dependencies=[SocialWrite])
async def accept_invite(ctx: CtxDep, circle_id: uuid.UUID) -> cs.CircleOut:
    circle = await circle_or_404(ctx, circle_id)
    if circle.my_state != "invited":
        raise _not_found()
    if circle.member_count >= circle.member_cap:
        raise ApiError(409, "circle_full", "This circle is full")
    await ctx.session.execute(
        text(
            "update app.circle_members set state = 'active', joined_at = now()"
            " where circle_id = :c and user_id = :me and state = 'invited'"
        ),
        {"c": circle_id, "me": ctx.user_id},
    )
    return await circle_or_404(ctx, circle_id)


@router.delete("/{circle_id}/members/{user_id}", operation_id="removeCircleMember", status_code=204)
async def remove_member(ctx: CtxDep, circle_id: uuid.UUID, user_id: uuid.UUID) -> Response:
    """Leave (yourself), decline an invitation, or remove someone (owner/admin). Access ends at once."""
    if user_id == ctx.user_id:
        role = (
            await ctx.session.execute(
                text("select role from app.circle_members where circle_id = :c and user_id = :me"),
                {"c": circle_id, "me": ctx.user_id},
            )
        ).scalar_one_or_none()
        if role is None:
            raise _not_found()
        if role == "owner":
            raise ApiError(409, "owner_cannot_leave", "The owner can delete the circle instead")
    else:
        my_role = await require_role(ctx, circle_id, "owner", "admin")
        target = (
            await ctx.session.execute(
                text("select role from app.circle_members where circle_id = :c and user_id = :u"),
                {"c": circle_id, "u": user_id},
            )
        ).scalar_one_or_none()
        if target is None:
            raise _not_found()
        if target == "owner" or (target == "admin" and my_role != "owner"):
            raise ApiError(403, "circle_role_required", "Only the owner can remove admins")
    await ctx.session.execute(
        text("delete from app.circle_members where circle_id = :c and user_id = :u"),
        {"c": circle_id, "u": user_id},
    )
    return Response(status_code=204)


@router.patch("/{circle_id}/members/{user_id}", operation_id="setCircleRole", dependencies=[SocialWrite])
async def set_role(
    ctx: CtxDep, circle_id: uuid.UUID, user_id: uuid.UUID, body: cs.RoleIn
) -> list[cs.CircleMemberOut]:
    await require_role(ctx, circle_id, "owner")
    updated = (
        await ctx.session.execute(
            text(
                "update app.circle_members set role = :r where circle_id = :c and user_id = :u"
                " and state = 'active' and role <> 'owner' returning user_id"
            ),
            {"r": body.role, "c": circle_id, "u": user_id},
        )
    ).first()
    if updated is None:
        raise _not_found()
    return await list_members(ctx, circle_id)


CIRCLE_FEED_SQL = """
select a.id, a.created_at from app.public_activities a
where a.circle_id = :c and a.status = 'active'
  and (a.expires_at is null or a.expires_at > now())
  and not exists (select 1 from app.mutes m where m.muter_id = :me and m.muted_id = a.author_id)
  and (cast(:c_at as timestamptz) is null or (a.created_at, a.id) < (cast(:c_at as timestamptz), cast(:c_id as uuid)))
order by a.created_at desc, a.id desc
limit :n
"""


@router.get("/{circle_id}/feed", operation_id="getCircleFeed")
async def circle_feed(
    ctx: CtxDep,
    circle_id: uuid.UUID,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> s.FeedOut:
    """Posts shared to the circle; RLS drops held, blocked and (for non-members) everything (T56)."""
    await require_role(ctx, circle_id)
    c_at, c_id = decode_cursor(cursor)
    rows = (
        await ctx.session.execute(
            text(CIRCLE_FEED_SQL),
            {"c": circle_id, "me": ctx.user_id, "c_at": c_at, "c_id": c_id, "n": limit + 1},
        )
    ).all()
    page = rows[:limit]
    items = await load_posts(ctx.session, ctx.user_id, [r.id for r in page])
    nxt = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return s.FeedOut(items=items, next_cursor=nxt)


@router.post("/{circle_id}/links", operation_id="createCircleLink", status_code=201, dependencies=[Attested])
async def create_circle_link(ctx: CtxDep, circle_id: uuid.UUID) -> cs.InviteLinkOut:
    """A single-use link that joins the circle directly; valid for 7 days (T57)."""
    await require_role(ctx, circle_id, "owner", "admin")
    circle = await circle_or_404(ctx, circle_id)
    if circle.member_count >= circle.member_cap:
        raise ApiError(409, "circle_full", "This circle is full")
    return await create_link(ctx, "circle", circle_id)
