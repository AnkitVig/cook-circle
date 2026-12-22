"""In-app notification inbox and per-kind social preferences (E15-T02, gap 18)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.notifications.inbox import DEFAULTS, summary
from cookcircle_api.social.common import SocialOn, decode_cursor, encode_cursor

router = APIRouter(prefix="/v1/notifications", tags=["notifications"], dependencies=[SocialOn])

Kind = Literal[
    "reaction",
    "comment",
    "reply",
    "follow",
    "follow_request",
    "tag",
    "system",
    "message",
    "circle",
    "gathering",
]
PrefKind = Literal[
    "reaction",
    "comment",
    "reply",
    "follow",
    "follow_request",
    "tag",
    "system",
    "message",
    "message_preview",
    "circle",
    "gathering",
]
Channel = Literal["push", "email", "in_app"]


class ActorOut(BaseModel):
    handle: str
    display_name: str
    avatar_media_id: uuid.UUID | None


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: Kind
    summary: str
    actors: list[ActorOut]
    actor_count: int
    object_ref: str
    read: bool
    created_at: datetime
    updated_at: datetime


class InboxOut(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None
    unread_count: int


class MarkReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


class MarkReadOut(BaseModel):
    updated: int


class SocialPref(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: PrefKind
    channel: Channel
    enabled: bool


@router.get("", operation_id="listNotifications")
async def list_notifications(
    ctx: CtxDep, cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 20
) -> InboxOut:
    c_at, c_id = decode_cursor(cursor)
    rows = (
        await ctx.session.execute(
            text(
                "select id, kind, actor_ids, actor_count, object_ref, data, read_at, created_at, updated_at"
                " from app.notifications where recipient_id = :me"
                " and (cast(:c_at as timestamptz) is null"
                "   or (created_at, id) < (cast(:c_at as timestamptz), cast(:c_id as uuid)))"
                " order by created_at desc, id desc limit :n"
            ),
            {"me": ctx.user_id, "c_at": c_at, "c_id": c_id, "n": limit + 1},
        )
    ).all()
    page = rows[:limit]
    actor_ids = {a for r in page for a in (r.actor_ids or [])[:3]}
    profiles = {
        p.user_id: p
        for p in (
            await ctx.session.execute(
                text(
                    "select user_id, handle::text as handle, display_name, avatar_media_id"
                    " from app.public_profiles where user_id = any(:ids) and not app.is_blocked_between(user_id, :me)"
                ),
                {"ids": list(actor_ids), "me": ctx.user_id},
            )
        ).all()
    }
    items = []
    for r in page:
        actors = [
            ActorOut(handle=p.handle, display_name=p.display_name, avatar_media_id=p.avatar_media_id)
            for a in (r.actor_ids or [])[:3]
            if (p := profiles.get(a)) is not None
        ]
        items.append(
            NotificationOut(
                id=r.id,
                kind=r.kind,
                summary=summary(r.kind, [a.display_name for a in actors], r.actor_count, dict(r.data or {})),
                actors=actors,
                actor_count=r.actor_count,
                object_ref=r.object_ref,
                read=r.read_at is not None,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    unread = (
        await ctx.session.execute(
            text("select count(*) from app.notifications where recipient_id = :me and read_at is null"),
            {"me": ctx.user_id},
        )
    ).scalar_one()
    nxt = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return InboxOut(items=items, next_cursor=nxt, unread_count=unread)


@router.post("/read", operation_id="markNotificationsRead")
async def mark_read(ctx: CtxDep, body: MarkReadIn) -> MarkReadOut:
    """Mark the given notifications read, or all unread ones when `ids` is omitted."""
    result = await ctx.session.execute(
        text(
            "update app.notifications set read_at = now() where recipient_id = :me and read_at is null"
            " and (cast(:ids as uuid[]) is null or id = any(cast(:ids as uuid[])))"
        ),
        {"me": ctx.user_id, "ids": body.ids},
    )
    return MarkReadOut(updated=result.rowcount)  # type: ignore[attr-defined]


@router.get("/preferences", operation_id="getSocialNotificationPreferences")
async def get_preferences(ctx: CtxDep) -> list[SocialPref]:
    """Effective per-kind settings. Quiet hours and channel master switches stay on
    `/v1/me/notification-preferences` (kind `social`)."""
    stored = {
        (r.kind, r.channel): r.enabled
        for r in (
            await ctx.session.execute(
                text("select kind, channel, enabled from app.social_notification_prefs where user_id = :me"),
                {"me": ctx.user_id},
            )
        ).all()
    }
    umbrella = {
        r.channel: r.enabled
        for r in (
            await ctx.session.execute(
                text(
                    "select channel, enabled from app.notification_preferences where user_id = :me and kind = 'social'"
                ),
                {"me": ctx.user_id},
            )
        ).all()
    }
    out = []
    for kind in (
        "reaction",
        "comment",
        "reply",
        "follow",
        "follow_request",
        "tag",
        "system",
        "message",
        "circle",
        "gathering",
    ):
        for channel in ("in_app", "push", "email"):
            default = umbrella.get(channel, DEFAULTS[channel])
            enabled = stored.get((kind, channel), default)
            if kind == "system" and channel == "in_app":
                enabled = True
            out.append(SocialPref.model_validate({"kind": kind, "channel": channel, "enabled": enabled}))
    # Message previews in pushes are opt-in only (D-195).
    out.append(
        SocialPref.model_validate(
            {
                "kind": "message_preview",
                "channel": "push",
                "enabled": stored.get(("message_preview", "push"), False),
            }
        )
    )
    return out


@router.put("/preferences", operation_id="updateSocialNotificationPreferences")
async def put_preferences(ctx: CtxDep, body: list[SocialPref]) -> list[SocialPref]:
    for p in body:
        await ctx.session.execute(
            text(
                "insert into app.social_notification_prefs (user_id, kind, channel, enabled) values (:u, :k, :c, :e)"
                " on conflict (user_id, kind, channel) do update set enabled = excluded.enabled"
            ),
            {"u": ctx.user_id, "k": p.kind, "c": p.channel, "e": p.enabled},
        )
    return await get_preferences(ctx)
