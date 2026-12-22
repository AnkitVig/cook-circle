"""Shared helpers for community routes: kill switches, profile lookups, guards, cursors, handles.

Every community surface ships behind a kill switch that defaults to off (D-090). A disabled
surface answers 404 `feature_disabled`, so clients treat it like a route that does not exist.
"""

import base64
import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.attestation.routes import require_attested
from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ratelimit import enforce
from cookcircle_api.common.switches import is_enabled

SOCIAL = "social.enabled"
POSTING = "social.posting.enabled"
FOR_YOU = "social.for_you.enabled"
CIRCLES = "social.circles.enabled"
GATHERINGS = "social.gatherings.enabled"
UGC = "ugc.recipes.enabled"


def feature_disabled() -> ApiError:
    return ApiError(404, "feature_disabled", "This feature isn't available yet")


async def check_switches(session: AsyncSession, *keys: str, any_of: bool = False) -> None:
    states = [await is_enabled(session, k) for k in keys]
    if (any_of and not any(states)) or (not any_of and not all(states)):
        raise feature_disabled()


def switch(*keys: str, any_of: bool = False) -> Callable[..., Awaitable[None]]:
    """Router/route dependency: 404 `feature_disabled` unless the switch(es) are on."""

    async def dependency(ctx: CtxDep) -> None:
        await check_switches(ctx.session, *keys, any_of=any_of)

    return dependency


SocialOn = Depends(switch(SOCIAL))
PostingOn = Depends(switch(SOCIAL, POSTING))
ForYouOn = Depends(switch(SOCIAL, FOR_YOU))
CirclesOn = Depends(switch(SOCIAL, CIRCLES))
GatheringsOn = Depends(switch(SOCIAL, GATHERINGS))
UgcOn = Depends(switch(UGC))
Attested = Depends(require_attested)


async def social_write(ctx: CtxDep) -> None:
    """Rate limit for every social write (constitution: limits apply to social writes)."""
    await enforce(ctx.session, "social.write", str(ctx.user_id))


SocialWrite = Depends(social_write)


# ---- profiles -----------------------------------------------------------------------------

NEUTRAL_UNAVAILABLE = "That handle isn't available. Try another one."
HANDLE_FORMAT = "Handles are 3 to 24 characters: lowercase letters, numbers, underscores and dots."
_HANDLE = re.compile(r"^[a-z0-9_.]{3,24}$")
# Characters that read alike in a handle; used only to compare against reserved/verified names.
_CONFUSABLE = str.maketrans(
    {"0": "o", "1": "l", "i": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "9": "g"}
)


def normalize_handle(raw: str) -> str:
    return raw.strip().removeprefix("@").lower()


def handle_format_ok(handle: str) -> bool:
    return (
        bool(_HANDLE.match(handle))
        and not handle.startswith(".")
        and not handle.endswith(".")
        and (".." not in handle)
    )


def skeleton(handle: str) -> str:
    s = handle.lower().translate(_CONFUSABLE).replace("_", "").replace(".", "")
    return s.replace("rn", "m").replace("vv", "w")


async def handle_problem(session: AsyncSession, handle: str) -> str | None:
    """None when free for the caller; otherwise `invalid_format` or `unavailable` (neutral)."""
    if not handle_format_ok(handle):
        return "invalid_format"
    reserved = (await session.execute(text("select handle::text from app.reserved_handles"))).scalars().all()
    verified = (await session.execute(text("select app.verified_handles()"))).scalars().all()
    sk = skeleton(handle)
    if handle in reserved or any(sk == skeleton(r) for r in [*reserved, *verified]):
        return "unavailable"
    taken = (await session.execute(text("select app.handle_in_use(:h)"), {"h": handle})).scalar_one()
    return "unavailable" if taken else None


async def my_profile(session: AsyncSession, user_id: uuid.UUID) -> Any:
    row = (
        await session.execute(
            text(
                "select user_id, handle::text as handle, is_private from app.public_profiles where user_id = :u"
            ),
            {"u": user_id},
        )
    ).first()
    if row is None:
        raise ApiError(
            403,
            "public_profile_required",
            "Create a public profile first",
            "Community features need a handle",
        )
    return row


async def profile_by_handle(session: AsyncSession, handle: str) -> Any:
    """RLS hides the profile of anyone who blocked the caller; all misses are the same 404."""
    row = (
        await session.execute(
            text(
                "select user_id, handle::text as handle, display_name, bio, avatar_media_id, is_private,"
                " verified_kind, created_at from app.public_profiles where handle::text = :h"
            ),
            {"h": normalize_handle(handle)},
        )
    ).first()
    if row is None:
        raise ApiError(404, "not_found", "Profile not found")
    return row


async def ensure_can_post(session: AsyncSession, user_id: uuid.UUID) -> None:
    restricted = (
        await session.execute(text("select app.has_posting_restriction(:u)"), {"u": user_id})
    ).scalar_one()
    if restricted:
        raise ApiError(403, "posting_suspended", "Posting is paused on this account", "You can still appeal")


async def blocked_between(session: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> bool:
    return bool(
        (await session.execute(text("select app.is_blocked_between(:a, :b)"), {"a": a, "b": b})).scalar_one()
    )


# ---- keyset cursors (gap 16) -------------------------------------------------------------


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{row_id}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[datetime | None, uuid.UUID | None]:
    if not cursor:
        return None, None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        ts, rid = raw.split("|", 1)
        return datetime.fromisoformat(ts), uuid.UUID(rid)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiError(422, "invalid_cursor", "This page link is no longer valid") from exc


# ---- database rule errors (spec 020) -------------------------------------------------------

# Codes raised by the social definer functions (migration 0017), mapped to API problems.
DB_RULES: dict[str, tuple[int, str]] = {
    "invite_invalid": (404, "This invite isn't valid. Ask for a new link."),
    "circle_full": (409, "This circle is full"),
    "not_found": (404, "Not found"),
    "not_a_friend": (422, "You can invite people who follow you"),
    "gathering_cancelled": (409, "This gathering was cancelled"),
    "invalid_reply": (422, "Reply going, maybe or declined"),
    "not_pending": (409, "This guest isn't waiting for approval"),
    "already_claimed": (409, "You're already bringing a dish. Unclaim it first."),
    "slot_taken": (409, "Someone already claimed that dish"),
    "one_slot_per_guest": (409, "You're already bringing a dish. Unclaim it first."),
}


async def db_rule(session: AsyncSession, sql: str, params: dict[str, Any]) -> Any:
    """Run a statement that may raise one of `DB_RULES`; the request rolls back on error."""
    try:
        return await session.execute(text(sql), params)
    except DBAPIError as exc:
        message = str(exc.orig)
        for code, (status, title) in DB_RULES.items():
            if code in message:
                api_code = "already_claimed" if code == "one_slot_per_guest" else code
                raise ApiError(status, api_code, title) from exc
        raise
