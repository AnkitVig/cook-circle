"""Gatherings: potlucks, lunches and dinners (spec 020 US3; PRD FR-16; D-244).

- Behind `social.enabled` + `social.gatherings.enabled` (default off).
- Guests come from the host's Friends (`direct`), the gathering's circle (`circle`) or a link
  (`link`). Direct and circle guests who reply Going are accepted while there's room, else
  waitlisted; link guests wait for the host (clarification 1). Every guest change runs in a
  definer function that locks the gathering row first (constitution V), so the limit holds.
- The exact address and dietary notes sit in their own RLS tables: the address for the host and
  accepted guests only (T58), notes for the host only (T59). Cancelling deletes both; the worker
  purges them 7 days after the gathering (`jobs.purge_gathering_addresses`).
- Guest lists: the host sees everyone; accepted guests see accepted guests; others see counts.
- The chat thread is a `gathering` conversation for the host and accepted guests, kept in step by
  the guest functions themselves; it is reachable only while `chat.enabled` is on.
- Notifications never include the address or notes.
"""

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ops import emit
from cookcircle_api.moderation import watchlist
from cookcircle_api.social import circle_schemas as cs
from cookcircle_api.social import schemas as s
from cookcircle_api.social.common import (
    Attested,
    GatheringsOn,
    SocialWrite,
    db_rule,
    my_profile,
)
from cookcircle_api.social.invites import create_link
from cookcircle_api.social.service import author_out

router = APIRouter(prefix="/v1/gatherings", tags=["gatherings"], dependencies=[GatheringsOn])

DEFAULT_LIMIT = 50
# A street number followed by a word ("12 Queen St") is an address, not a neighbourhood (CHK007).
_STREET = re.compile(r"\d+\s*[A-Za-z]{2,}")


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "Gathering not found")


def _clean_text(title: str | None, details: str | None) -> None:
    if watchlist.matches(title, details):
        raise ApiError(422, "name_not_allowed", "Please choose a different title or description")


def _neighbourhood(value: str) -> str:
    v = value.strip()
    if _STREET.search(v):
        raise ApiError(
            422,
            "neighbourhood_too_precise",
            "Use a neighbourhood or area name here; the exact address goes in the address field",
        )
    return v


def _future(starts_at: datetime, ends_at: datetime | None) -> None:
    if starts_at.tzinfo is None:
        raise ApiError(422, "invalid_time", "Include a time zone with the start time")
    if starts_at <= datetime.now(UTC):
        raise ApiError(422, "invalid_time", "Pick a time in the future")
    if ends_at is not None and ends_at <= starts_at:
        raise ApiError(422, "invalid_time", "The end time must be after the start")


async def _notify(ctx: CtxDep, topic: str, gid: uuid.UUID, targets: list[Any]) -> None:
    for target in dict.fromkeys(str(t) for t in targets):
        if target != str(ctx.user_id):
            await emit(
                ctx.session,
                topic,
                {"gathering_id": str(gid), "actor_id": str(ctx.user_id), "target_id": target},
            )


# ---- reading ------------------------------------------------------------------------------

GATHERING_SQL = """
select g.id, g.host_id, g.kind, g.title, g.details, g.starts_at, g.ends_at, g.neighbourhood,
       coalesce(g.guest_limit, 50) as guest_limit, g.status, g.circle_id, g.conversation_id,
       p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind,
       c.name as circle_name
from app.gatherings g
join app.public_profiles p on p.user_id = g.host_id
left join app.circles c on c.id = g.circle_id
where g.id = :g
"""


async def gathering_out(ctx: CtxDep, gid: uuid.UUID) -> cs.GatheringOut:
    g = (await ctx.session.execute(text(GATHERING_SQL), {"g": gid})).first()
    if g is None:
        raise _not_found()
    is_host = g.host_id == ctx.user_id
    address = (
        await ctx.session.execute(
            text("select address from app.gathering_addresses where gathering_id = :g"), {"g": gid}
        )
    ).scalar_one_or_none()
    mine = (
        await ctx.session.execute(
            text(
                "select x.rsvp, x.status, x.source, n.note from app.gathering_guests x"
                " left join app.gathering_dietary_notes n on n.gathering_id = x.gathering_id and n.user_id = x.user_id"
                " where x.gathering_id = :g and x.user_id = :me"
            ),
            {"g": gid, "me": ctx.user_id},
        )
    ).first()
    counts = (await ctx.session.execute(text("select * from app.gathering_counts(:g)"), {"g": gid})).one()
    can_see = is_host or (mine is not None and mine.status == "accepted" and g.status == "scheduled")
    guests: list[cs.GuestOut] = []
    if can_see:
        rows = (
            await ctx.session.execute(
                text(
                    "select x.user_id, x.rsvp, x.status, x.source, p.handle::text as handle, p.display_name,"
                    " p.avatar_media_id, p.verified_kind"
                    " from app.gathering_guests x join app.public_profiles p on p.user_id = x.user_id"
                    " where x.gathering_id = :g and (x.user_id = :me or not app.is_blocked_between(x.user_id, :me))"
                    " order by case x.status when 'accepted' then 0 when 'pending' then 1"
                    "   when 'waitlisted' then 2 else 3 end, x.status_at, x.user_id"
                ),
                {"g": gid, "me": ctx.user_id},
            )
        ).all()
        guests = [
            cs.GuestOut(
                user_id=r.user_id,
                author=author_out(r),
                rsvp=r.rsvp,
                status=r.status,
                source=r.source if is_host else None,
            )
            for r in rows
        ]
    slot_rows = (
        await ctx.session.execute(
            text(
                "select sl.id, sl.course, sl.label, sl.claimed_by, p.handle::text as handle, p.display_name,"
                " p.avatar_media_id, p.verified_kind, r.id as recipe_id, v.title as recipe_title, v.emoji,"
                " r.owner_type"
                " from app.gathering_dish_slots sl"
                " left join app.public_profiles p on p.user_id = sl.claimed_by"
                "   and not app.is_blocked_between(sl.claimed_by, :me)"
                " left join app.recipes r on r.id = sl.recipe_id and r.status <> 'withdrawn' and app.can_view_recipe(r.id)"
                " left join app.recipe_versions v on v.id = r.current_version_id"
                " where sl.gathering_id = :g order by sl.position, sl.id"
            ),
            {"g": gid, "me": ctx.user_id},
        )
    ).all()
    slots = [
        cs.SlotOut(
            id=r.id,
            course=r.course,
            label=r.label,
            claimed_by=author_out(r) if r.claimed_by and r.handle else None,
            claimed_by_me=r.claimed_by == ctx.user_id,
            recipe=s.RecipeRef(
                recipe_id=r.recipe_id, title=r.recipe_title, emoji=r.emoji, community=r.owner_type == "user"
            )
            if r.recipe_id and r.recipe_title
            else None,
        )
        for r in slot_rows
    ]
    return cs.GatheringOut(
        id=g.id,
        kind=g.kind,
        title=g.title,
        details=g.details,
        starts_at=g.starts_at,
        ends_at=g.ends_at,
        neighbourhood=g.neighbourhood,
        address=address if can_see else None,
        guest_limit=g.guest_limit,
        status=g.status,
        host=author_out(g),
        is_host=is_host,
        circle={"id": str(g.circle_id), "name": g.circle_name} if g.circle_id and g.circle_name else None,
        my_guest=cs.MyGuest(rsvp=mine.rsvp, status=mine.status, source=mine.source, dietary_note=mine.note)
        if mine is not None
        else None,
        counts=cs.GatheringCounts(
            accepted=counts.accepted,
            waitlisted=counts.waitlisted,
            pending=counts.pending if is_host else None,
        ),
        guests=guests,
        slots=slots,
        conversation_id=g.conversation_id if can_see else None,
    )


@router.get("", operation_id="listGatherings")
async def list_gatherings(ctx: CtxDep) -> list[cs.GatheringCard]:
    """Upcoming gatherings you host, were invited to, or that your circles can see."""
    rows = (
        await ctx.session.execute(
            text(
                "select g.id, g.kind, g.title, g.starts_at, g.neighbourhood, g.status, g.host_id,"
                " p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind,"
                " x.status as my_status, x.rsvp as my_rsvp"
                " from app.my_gathering_ids(now() - interval '6 hours') i"
                " join app.gatherings g on g.id = i"
                " join app.public_profiles p on p.user_id = g.host_id"
                " left join app.gathering_guests x on x.gathering_id = g.id and x.user_id = :me"
                " order by g.starts_at, g.id"
            ),
            {"me": ctx.user_id},
        )
    ).all()
    return [
        cs.GatheringCard(
            id=r.id,
            kind=r.kind,
            title=r.title,
            starts_at=r.starts_at,
            neighbourhood=r.neighbourhood,
            status=r.status,
            host=author_out(r),
            is_host=r.host_id == ctx.user_id,
            my_status=r.my_status,
            my_rsvp=r.my_rsvp,
        )
        for r in rows
    ]


@router.get("/{gathering_id}", operation_id="getGathering")
async def get_gathering(ctx: CtxDep, gathering_id: uuid.UUID) -> cs.GatheringOut:
    return await gathering_out(ctx, gathering_id)


# ---- host actions -------------------------------------------------------------------------


IdempotencyKey = Header(default=None, description="Retries with the same key replay")


async def _create(ctx: CtxDep, body: cs.GatheringIn) -> uuid.UUID:
    await my_profile(ctx.session, ctx.user_id)
    _future(body.starts_at, body.ends_at)
    title = body.title.strip()
    details = (body.details or "").strip() or None
    _clean_text(title, details)
    neighbourhood = _neighbourhood(body.neighbourhood)
    if body.circle_id is not None:
        member = (
            await ctx.session.execute(text("select app.is_circle_member(:c)"), {"c": body.circle_id})
        ).scalar_one()
        if not member:
            raise ApiError(403, "not_circle_member", "You can plan gatherings only for circles you belong to")
    gid = uuid.uuid4()
    await ctx.session.execute(
        text(
            "insert into app.gatherings (id, host_id, kind, title, details, starts_at, ends_at, neighbourhood,"
            " guest_limit, circle_id) values (:id, :me, :k, :t, :d, :s, :e, :n, :l, :c)"
        ),
        {
            "id": gid,
            "me": ctx.user_id,
            "k": body.kind,
            "t": title,
            "d": details,
            "s": body.starts_at,
            "e": body.ends_at,
            "n": neighbourhood,
            "l": body.guest_limit,
            "c": body.circle_id,
        },
    )
    await ctx.session.execute(
        text("insert into app.gathering_addresses (gathering_id, address) values (:g, :a)"),
        {"g": gid, "a": body.address.strip()},
    )
    for position, slot in enumerate(body.slots):
        await ctx.session.execute(
            text(
                "insert into app.gathering_dish_slots (gathering_id, position, course, label) values (:g, :p, :c, :l)"
            ),
            {"g": gid, "p": position, "c": slot.course, "l": slot.label.strip()},
        )
    invited = await _invite(ctx, gid, body.invite_user_ids)
    targets = list(invited)
    if body.circle_id is not None:
        circle_members = (
            (
                await ctx.session.execute(
                    text("select user_id from app.circle_members where circle_id = :c and state = 'active'"),
                    {"c": body.circle_id},
                )
            )
            .scalars()
            .all()
        )
        targets.extend(circle_members)
    await _notify(ctx, "social.gathering_invited", gid, targets)
    return gid


async def _invite(ctx: CtxDep, gid: uuid.UUID, user_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    added = []
    for uid in dict.fromkeys(user_ids):
        inserted = (
            await db_rule(ctx.session, "select app.gathering_invite(:g, :u)", {"g": gid, "u": uid})
        ).scalar_one()
        if inserted:
            added.append(uid)
    return added


@router.post("", operation_id="createGathering", status_code=201, dependencies=[Attested, SocialWrite])
async def create_gathering(
    ctx: CtxDep, body: cs.GatheringIn, idempotency_key: str | None = IdempotencyKey
) -> JSONResponse:
    """Plan a potluck, lunch or dinner. The address is stored apart and shared only with accepted guests."""

    async def handler() -> tuple[int, Any]:
        gid = await _create(ctx, body)
        return 201, await gathering_out(ctx, gid)

    # Only a reference is stored with the idempotency key: the address must not be kept there.
    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        "social.gathering",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
        stored=lambda body: {"id": body["id"]},
        rebuild=lambda ref: gathering_out(ctx, uuid.UUID(ref["id"])),
    )


async def _host_gathering(ctx: CtxDep, gid: uuid.UUID) -> Any:
    row = (
        await ctx.session.execute(
            text(
                "select id, status, starts_at, ends_at from app.gatherings where id = :g and host_id = :me for update"
            ),
            {"g": gid, "me": ctx.user_id},
        )
    ).first()
    if row is None:
        raise _not_found()
    if row.status != "scheduled":
        raise ApiError(409, "gathering_cancelled", "This gathering was cancelled")
    return row


async def _guest_ids(ctx: CtxDep, gid: uuid.UUID, statuses: tuple[str, ...]) -> list[uuid.UUID]:
    return list(
        (
            await ctx.session.execute(
                text("select user_id from app.gathering_guests where gathering_id = :g and status = any(:s)"),
                {"g": gid, "s": list(statuses)},
            )
        )
        .scalars()
        .all()
    )


@router.patch("/{gathering_id}", operation_id="updateGathering", dependencies=[SocialWrite])
async def update_gathering(ctx: CtxDep, gathering_id: uuid.UUID, body: cs.GatheringPatch) -> cs.GatheringOut:
    row = await _host_gathering(ctx, gathering_id)
    sets: dict[str, Any] = {}
    if body.title is not None:
        sets["title"] = body.title.strip()
    if "details" in body.model_fields_set:
        sets["details"] = (body.details or "").strip() or None
    _clean_text(sets.get("title"), sets.get("details"))
    if body.neighbourhood is not None:
        sets["neighbourhood"] = _neighbourhood(body.neighbourhood)
    if body.starts_at is not None or "ends_at" in body.model_fields_set:
        starts = body.starts_at or row.starts_at
        ends = body.ends_at if "ends_at" in body.model_fields_set else row.ends_at
        _future(starts, ends)
        sets["starts_at"], sets["ends_at"] = starts, ends
    if "guest_limit" in body.model_fields_set:
        accepted = len(await _guest_ids(ctx, gathering_id, ("accepted",)))
        if body.guest_limit is not None and body.guest_limit < accepted:
            raise ApiError(409, "limit_below_accepted", f"{accepted} guests are already coming")
        sets["guest_limit"] = body.guest_limit
    if sets:
        assignments = ", ".join(f"{k} = :{k}" for k in sets)
        await ctx.session.execute(
            text(f"update app.gatherings set {assignments}, updated_at = now() where id = :g"),  # noqa: S608
            {**sets, "g": gathering_id},
        )
    if body.address is not None:
        await ctx.session.execute(
            text(
                "insert into app.gathering_addresses (gathering_id, address) values (:g, :a)"
                " on conflict (gathering_id) do update set address = excluded.address"
            ),
            {"g": gathering_id, "a": body.address.strip()},
        )
    if "guest_limit" in sets:
        # A raised limit opens places for the waitlist (promotion notifies them itself).
        await db_rule(ctx.session, "select * from app.gathering_refresh_waitlist(:g)", {"g": gathering_id})
    if sets or body.address is not None:
        await _notify(
            ctx,
            "social.gathering_changed",
            gathering_id,
            await _guest_ids(ctx, gathering_id, ("accepted", "waitlisted", "pending")),
        )
    return await gathering_out(ctx, gathering_id)


@router.post("/{gathering_id}/cancel", operation_id="cancelGathering", dependencies=[SocialWrite])
async def cancel_gathering(ctx: CtxDep, gathering_id: uuid.UUID) -> cs.GatheringOut:
    """Deletes the address and dietary notes at once, ends the chat and tells the guests."""
    affected = (
        (await db_rule(ctx.session, "select * from app.gathering_cancel(:g)", {"g": gathering_id}))
        .scalars()
        .all()
    )
    await _notify(ctx, "social.gathering_cancelled", gathering_id, list(affected))
    return await gathering_out(ctx, gathering_id)


@router.post(
    "/{gathering_id}/invites", operation_id="inviteToGathering", dependencies=[Attested, SocialWrite]
)
async def invite_guests(ctx: CtxDep, gathering_id: uuid.UUID, body: cs.UserIdsIn) -> cs.GatheringOut:
    """Invite people who follow you. They're accepted when they reply Going, while there's room."""
    added = await _invite(ctx, gathering_id, body.user_ids)
    await _notify(ctx, "social.gathering_invited", gathering_id, added)
    return await gathering_out(ctx, gathering_id)


@router.post(
    "/{gathering_id}/links", operation_id="createGatheringLink", status_code=201, dependencies=[Attested]
)
async def create_gathering_link(ctx: CtxDep, gathering_id: uuid.UUID) -> cs.InviteLinkOut:
    """A single-use link. Whoever opens it waits for your approval before seeing the address."""
    await _host_gathering(ctx, gathering_id)
    return await create_link(ctx, "gathering", gathering_id)


@router.post(
    "/{gathering_id}/guests/{user_id}/approve", operation_id="approveGuest", dependencies=[SocialWrite]
)
async def approve_guest(ctx: CtxDep, gathering_id: uuid.UUID, user_id: uuid.UUID) -> cs.GatheringOut:
    status = (
        await db_rule(ctx.session, "select app.gathering_approve(:g, :u)", {"g": gathering_id, "u": user_id})
    ).scalar_one()
    topic = "social.gathering_promoted" if status == "accepted" else "social.gathering_changed"
    await _notify(ctx, topic, gathering_id, [user_id])
    return await gathering_out(ctx, gathering_id)


@router.delete("/{gathering_id}/guests/{user_id}", operation_id="removeGuest", status_code=204)
async def remove_guest(ctx: CtxDep, gathering_id: uuid.UUID, user_id: uuid.UUID) -> Response:
    """The host removes a guest, or a guest leaves. Their place goes to the waitlist."""
    await db_rule(
        ctx.session, "select * from app.gathering_remove_guest(:g, :u)", {"g": gathering_id, "u": user_id}
    )
    return Response(status_code=204)


# ---- guest actions ------------------------------------------------------------------------


@router.put("/{gathering_id}/rsvp", operation_id="rsvpGathering", dependencies=[Attested, SocialWrite])
async def rsvp(ctx: CtxDep, gathering_id: uuid.UUID, body: cs.RsvpIn) -> cs.GatheringOut:
    """Going, maybe or can't go. Setting the same reply again changes nothing (PUT)."""
    await my_profile(ctx.session, ctx.user_id)
    status = (
        await db_rule(ctx.session, "select app.gathering_rsvp(:g, :r)", {"g": gathering_id, "r": body.rsvp})
    ).scalar_one()
    if status == "pending":
        host = (
            await ctx.session.execute(text("select app.gathering_host(:g)"), {"g": gathering_id})
        ).scalar_one()
        await _notify(ctx, "social.gathering_request", gathering_id, [host])
    return await gathering_out(ctx, gathering_id)


@router.put("/{gathering_id}/dietary-note", operation_id="setDietaryNote", dependencies=[SocialWrite])
async def set_dietary_note(ctx: CtxDep, gathering_id: uuid.UUID, body: cs.DietaryNoteIn) -> cs.GatheringOut:
    """Only the host will see this, and only for this gathering. It's deleted after the gathering."""
    status = (
        await ctx.session.execute(text("select app.gathering_guest_status(:g)"), {"g": gathering_id})
    ).scalar_one()
    if status is None:
        raise _not_found()
    await ctx.session.execute(
        text(
            "insert into app.gathering_dietary_notes (gathering_id, user_id, note) values (:g, :me, :n)"
            " on conflict (gathering_id, user_id) do update set note = excluded.note, updated_at = now()"
        ),
        {"g": gathering_id, "me": ctx.user_id, "n": body.note.strip()},
    )
    return await gathering_out(ctx, gathering_id)


@router.delete("/{gathering_id}/dietary-note", operation_id="deleteDietaryNote", status_code=204)
async def delete_dietary_note(ctx: CtxDep, gathering_id: uuid.UUID) -> Response:
    await ctx.session.execute(
        text("delete from app.gathering_dietary_notes where gathering_id = :g and user_id = :me"),
        {"g": gathering_id, "me": ctx.user_id},
    )
    return Response(status_code=204)


@router.get("/{gathering_id}/dietary-notes", operation_id="listDietaryNotes")
async def list_dietary_notes(ctx: CtxDep, gathering_id: uuid.UUID) -> list[cs.DietaryNoteOut]:
    """Host only (T59)."""
    host = (
        await ctx.session.execute(text("select app.is_gathering_host(:g)"), {"g": gathering_id})
    ).scalar_one()
    if not host:
        raise _not_found()
    rows = (
        await ctx.session.execute(
            text(
                "select n.user_id, n.note, p.handle::text as handle, p.display_name, p.avatar_media_id,"
                " p.verified_kind from app.gathering_dietary_notes n"
                " join app.public_profiles p on p.user_id = n.user_id"
                " where n.gathering_id = :g order by p.display_name, n.user_id"
            ),
            {"g": gathering_id},
        )
    ).all()
    return [cs.DietaryNoteOut(user_id=r.user_id, author=author_out(r), note=r.note) for r in rows]


@router.post("/{gathering_id}/slots", operation_id="addDishSlot", status_code=201, dependencies=[SocialWrite])
async def add_slot(ctx: CtxDep, gathering_id: uuid.UUID, body: cs.SlotIn) -> cs.GatheringOut:
    await _host_gathering(ctx, gathering_id)
    position = (
        await ctx.session.execute(
            text(
                "select coalesce(max(position) + 1, 0) from app.gathering_dish_slots where gathering_id = :g"
            ),
            {"g": gathering_id},
        )
    ).scalar_one()
    if position > 29:
        raise ApiError(422, "too_many_slots", "A gathering can list up to 30 dishes")
    await ctx.session.execute(
        text(
            "insert into app.gathering_dish_slots (gathering_id, position, course, label) values (:g, :p, :c, :l)"
        ),
        {"g": gathering_id, "p": position, "c": body.course, "l": body.label.strip()},
    )
    return await gathering_out(ctx, gathering_id)


@router.post(
    "/{gathering_id}/slots/{slot_id}/claim", operation_id="claimDishSlot", dependencies=[SocialWrite]
)
async def claim_slot(
    ctx: CtxDep, gathering_id: uuid.UUID, slot_id: uuid.UUID, body: cs.ClaimIn
) -> cs.GatheringOut:
    if body.recipe_id is not None:
        ok = (
            await ctx.session.execute(text("select app.can_view_recipe(:r)"), {"r": body.recipe_id})
        ).scalar_one()
        if not ok:
            raise ApiError(422, "invalid_recipe", "That recipe isn't available")
    await _slot_in(ctx, gathering_id, slot_id)
    await db_rule(ctx.session, "select app.gathering_claim_slot(:s, :r)", {"s": slot_id, "r": body.recipe_id})
    return await gathering_out(ctx, gathering_id)


@router.delete("/{gathering_id}/slots/{slot_id}/claim", operation_id="unclaimDishSlot")
async def unclaim_slot(ctx: CtxDep, gathering_id: uuid.UUID, slot_id: uuid.UUID) -> cs.GatheringOut:
    await _slot_in(ctx, gathering_id, slot_id)
    await db_rule(ctx.session, "select app.gathering_unclaim_slot(:s)", {"s": slot_id})
    return await gathering_out(ctx, gathering_id)


async def _slot_in(ctx: CtxDep, gathering_id: uuid.UUID, slot_id: uuid.UUID) -> None:
    found = (
        await ctx.session.execute(
            text("select 1 from app.gathering_dish_slots where id = :s and gathering_id = :g"),
            {"s": slot_id, "g": gathering_id},
        )
    ).first()
    if found is None:
        raise ApiError(404, "not_found", "Dish not found")
