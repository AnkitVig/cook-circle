"""Notification fan-out (E15-T02, gap 18, D-035). Worker role only.

- Events with the same `group_key` within 15 minutes merge into one unread row
  ("Maya and 4 others reacted to your cook"); only a new row can push (T43).
- Preferences: a per-kind toggle in `social_notification_prefs` wins; otherwise the `social`
  row in `notification_preferences` (channel switch and quiet hours); otherwise on. Legal and
  safety notices (kind `system`) always reach the in-app inbox.
- Push: at most 5 social pushes per local day, never during quiet hours (deferred to the end of
  the window), never when `notifications.push.enabled` is off, and never with nutrition text.
"""

import json
import uuid
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.ops import utcnow
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.notifications import push
from cookcircle_api.social.jobs import worker_enqueue

log = structlog.get_logger()

GROUP_WINDOW = timedelta(minutes=15)
DAILY_SOCIAL_PUSH_CAP = 5
DEFAULTS = {"in_app": True, "push": True, "email": False}

# Short, neutral copy. Nothing about food amounts, nutrients, weight or the household.
VERBS = {
    "reaction": "reacted to your cook",
    "comment": "commented on your cook",
    "reply": "replied to your comment",
    "follow": "started following you",
    "follow_request": "asked to follow you",
    "tag": "tagged you in a cook",
}
# Circle and gathering events (spec 020). Never the address, notes or anything about food amounts.
EVENT_VERBS = {
    "circle_invited": "invited you to a circle",
    "gathering_invited": "invited you to a gathering",
    "gathering_changed": "updated a gathering",
    "gathering_request": "asked to join your gathering",
    "gathering_cancelled": "cancelled a gathering",
}
SYSTEM_MESSAGES = {
    "rights_notice_received": "We received a copyright notice about something you shared. It's hidden while we review it.",
    "rights_notice_upheld": "A copyright notice about something you shared was upheld.",
    "rights_notice_rejected": "A copyright notice about something you shared was rejected; it's visible again.",
    "moderation_action": "We took action on something you shared. You can appeal from your account.",
    "appeal_decided": "We've reviewed your appeal.",
    "recipe_review": "Your recipe needs a quick review before it can be public.",
}


def summary(kind: str, names: list[str], count: int, data: dict[str, Any]) -> str:
    if kind == "system":
        return SYSTEM_MESSAGES.get(str(data.get("message_key")), "An update about your account.")
    if kind == "message":
        who = names[0] if names else "someone"
        return f"New message from {who}" + (
            f" and {count - 1} other" + ("s" if count > 2 else "") if count > 1 else ""
        )
    lead = names[0] if names else "Someone"
    if kind == "gathering" and data.get("event") == "gathering_promoted":
        return "A place opened up at a gathering. You're going!"
    if kind in ("circle", "gathering"):
        return f"{lead} {EVENT_VERBS.get(str(data.get('event')), 'has an update for you')}"
    others = count - 1
    if others >= 1:
        lead = f"{lead} and {others} other" + ("s" if others > 1 else "")
    return f"{lead} {VERBS.get(kind, 'interacted with your post')}"


async def channel_enabled(session: AsyncSession, user_id: Any, kind: str, channel: str) -> bool:
    if kind == "system" and channel == "in_app":
        return True
    specific = (
        await session.execute(
            text(
                "select enabled from app.social_notification_prefs where user_id = :u and kind = :k and channel = :c"
            ),
            {"u": user_id, "k": kind, "c": channel},
        )
    ).scalar_one_or_none()
    if specific is not None:
        return bool(specific)
    umbrella = (
        await session.execute(
            text(
                "select enabled from app.notification_preferences where user_id = :u and kind = 'social'"
                " and channel = :c"
            ),
            {"u": user_id, "c": channel},
        )
    ).scalar_one_or_none()
    return DEFAULTS[channel] if umbrella is None else bool(umbrella)


async def deliver(
    session: AsyncSession,
    *,
    recipient_id: Any,
    kind: str,
    group_key: str,
    object_ref: str,
    actor_id: Any = None,
    data: dict[str, Any] | None = None,
) -> None:
    recipient = str(recipient_id)
    actor = str(actor_id) if actor_id else None
    if actor and actor == recipient:
        return
    status = (
        await session.execute(text("select status from app.profiles where id = :u"), {"u": recipient})
    ).scalar_one_or_none()
    if status != "active":
        return
    if actor:
        quiet = (
            await session.execute(
                text(
                    "select exists (select 1 from app.blocks where (blocker_id = :r and blocked_id = :a)"
                    "   or (blocker_id = :a and blocked_id = :r))"
                    " or exists (select 1 from app.mutes where muter_id = :r and muted_id = :a)"
                ),
                {"r": recipient, "a": actor},
            )
        ).scalar_one()
        if quiet:
            return
    if not await channel_enabled(session, recipient, kind, "in_app"):
        return
    existing = (
        await session.execute(
            text(
                "select id, actor_ids from app.notifications where recipient_id = :r and group_key = :g"
                " and read_at is null and created_at > :since order by created_at desc limit 1 for update"
            ),
            {"r": recipient, "g": group_key, "since": utcnow() - GROUP_WINDOW},
        )
    ).first()
    if existing is not None:
        if actor and uuid.UUID(actor) not in (existing.actor_ids or []):
            await session.execute(
                text(
                    "update app.notifications set actor_ids = array_prepend(cast(:a as uuid), actor_ids),"
                    " actor_count = actor_count + 1, updated_at = now() where id = :i"
                ),
                {"a": actor, "i": existing.id},
            )
        return
    notification_id = uuid.uuid4()
    await session.execute(
        text(
            "insert into app.notifications (id, recipient_id, kind, group_key, actor_ids, actor_count,"
            " object_ref, data) values (:i, :r, :k, :g, cast(:actors as uuid[]), :n, :o, cast(:d as jsonb))"
        ),
        {
            "i": notification_id,
            "r": recipient,
            "k": kind,
            "g": group_key,
            "actors": [actor] if actor else [],
            "n": 1 if actor else 0,
            "o": object_ref,
            "d": _json(data or {}),
        },
    )
    await worker_enqueue(
        session,
        "notifications.push",
        {"notification_id": str(notification_id)},
        dedupe_key=f"push:{notification_id}",
    )


def _json(value: Any) -> str:
    return json.dumps(value, default=str)


# ---- topic handlers -----------------------------------------------------------------------


async def _post_author(session: AsyncSession, activity_id: Any) -> Any:
    return (
        await session.execute(
            text("select author_id from app.public_activities where id = :a and status = 'active'"),
            {"a": activity_id},
        )
    ).scalar_one_or_none()


async def on_reaction(session: AsyncSession, payload: dict[str, Any]) -> None:
    if not payload.get("added"):
        return
    aid = payload["activity_id"]
    author = await _post_author(session, aid)
    if author:
        await deliver(
            session,
            recipient_id=author,
            kind="reaction",
            group_key=f"reaction:activity:{aid}",
            object_ref=f"post:{aid}",
            actor_id=payload.get("actor_id"),
        )


async def on_comment(session: AsyncSession, payload: dict[str, Any]) -> None:
    if not payload.get("created"):
        return
    aid = payload["activity_id"]
    author = await _post_author(session, aid)
    if author:
        await deliver(
            session,
            recipient_id=author,
            kind="comment",
            group_key=f"comment:activity:{aid}",
            object_ref=f"post:{aid}",
            actor_id=payload.get("actor_id"),
        )
    parent_author = payload.get("parent_author_id")
    if parent_author and parent_author != str(author):
        await deliver(
            session,
            recipient_id=parent_author,
            kind="reply",
            group_key=f"reply:activity:{aid}",
            object_ref=f"post:{aid}",
            actor_id=payload.get("actor_id"),
        )


async def on_followed(session: AsyncSession, payload: dict[str, Any]) -> None:
    target = payload["target_id"]
    await deliver(
        session,
        recipient_id=target,
        kind="follow",
        group_key=f"follow:user:{target}",
        object_ref="followers",
        actor_id=payload.get("actor_id"),
    )


async def on_follow_requested(session: AsyncSession, payload: dict[str, Any]) -> None:
    target = payload["target_id"]
    await deliver(
        session,
        recipient_id=target,
        kind="follow_request",
        group_key=f"follow_request:user:{target}",
        object_ref="follow_requests",
        actor_id=payload.get("actor_id"),
    )


async def on_tagged(session: AsyncSession, payload: dict[str, Any]) -> None:
    aid = payload["activity_id"]
    await deliver(
        session,
        recipient_id=payload["target_id"],
        kind="tag",
        group_key=f"tag:activity:{aid}",
        object_ref=f"post:{aid}",
        actor_id=payload.get("actor_id"),
    )


async def on_deliver(session: AsyncSession, payload: dict[str, Any]) -> None:
    await deliver(
        session,
        recipient_id=payload["recipient_id"],
        kind=payload["kind"],
        group_key=payload["group_key"],
        object_ref=payload["object_ref"],
        actor_id=payload.get("actor_id"),
        data=payload.get("data") or {},
    )


def _event_handler(kind: str, event: str, ref_key: str) -> Any:
    async def handle(session: AsyncSession, payload: dict[str, Any]) -> None:
        ref = payload[ref_key]
        await deliver(
            session,
            recipient_id=payload["target_id"],
            kind=kind,
            group_key=f"{event}:{ref}",
            object_ref=f"{kind}:{ref}",
            actor_id=payload.get("actor_id"),
            data={"event": event},
        )

    return handle


# ---- push job -----------------------------------------------------------------------------


def _quiet_until(now_local: datetime, start: int | None, end: int | None) -> datetime | None:
    """End of the quiet window containing `now_local`, or None when outside it."""
    if start is None or end is None or start == end:
        return None
    minute = now_local.hour * 60 + now_local.minute
    inside = start <= minute < end if start < end else (minute >= start or minute < end)
    if not inside:
        return None
    end_today = datetime.combine(now_local.date(), time(end // 60, end % 60), now_local.tzinfo)
    return end_today if end_today > now_local else end_today + timedelta(days=1)


async def _preview_opted_in(session: AsyncSession, user_id: Any) -> bool:
    """Chat pushes say only who wrote; the text needs an explicit opt-in (D-071, D-195)."""
    enabled = (
        await session.execute(
            text(
                "select enabled from app.social_notification_prefs where user_id = :u"
                " and kind = 'message_preview' and channel = 'push'"
            ),
            {"u": user_id},
        )
    ).scalar_one_or_none()
    return bool(enabled)


async def _message_preview(session: AsyncSession, object_ref: str, recipient_id: Any) -> str | None:
    """The worker bypasses RLS, so re-check what RLS would: the recipient is still an active
    member, the conversation hasn't ended, the message is visible, and no block exists (D-211)."""
    if not object_ref.startswith("message:"):
        return None
    body = (
        await session.execute(
            text(
                "select m.body from app.messages m join app.conversations c on c.id = m.conversation_id"
                " where m.id = cast(:m as uuid) and m.deleted_at is null and m.hidden_at is null"
                " and c.ended_at is null"
                " and exists (select 1 from app.conversation_members cm where cm.conversation_id = c.id"
                "   and cm.user_id = :r and cm.left_at is null)"
                " and not exists (select 1 from app.blocks b where (b.blocker_id = m.sender_id and b.blocked_id = :r)"
                "   or (b.blocker_id = :r and b.blocked_id = m.sender_id))"
            ),
            {"m": object_ref.removeprefix("message:"), "r": recipient_id},
        )
    ).scalar_one_or_none()
    if not body:
        return None
    text_body = str(body)
    return text_body if len(text_body) <= 80 else text_body[:79] + "…"


async def send_push(session: AsyncSession, payload: dict[str, Any]) -> None:
    n = (
        await session.execute(
            text(
                "select n.id, n.recipient_id, n.kind, n.actor_ids, n.actor_count, n.object_ref, n.data,"
                " n.read_at, n.pushed_at, n.push_state, p.time_zone from app.notifications n"
                " join app.profiles p on p.id = n.recipient_id where n.id = :i for update of n"
            ),
            {"i": payload["notification_id"]},
        )
    ).first()
    if n is None or n.pushed_at is not None or n.read_at is not None or n.push_state in ("sent", "skipped"):
        return

    async def mark(state: str) -> None:
        await session.execute(
            text("update app.notifications set push_state = :s where id = :i"), {"s": state, "i": n.id}
        )

    if not await is_enabled(session, "notifications.push.enabled") or not await channel_enabled(
        session, n.recipient_id, n.kind, "push"
    ):
        await mark("skipped")
        return
    try:
        tz = ZoneInfo(n.time_zone or "America/Toronto")
    except (KeyError, ValueError):
        tz = ZoneInfo("America/Toronto")
    now_local = utcnow().astimezone(tz)
    window = (
        await session.execute(
            text(
                "select quiet_start, quiet_end from app.notification_preferences where user_id = :u"
                " and kind = 'social' and channel = 'push'"
            ),
            {"u": n.recipient_id},
        )
    ).first()
    resume = _quiet_until(now_local, window.quiet_start, window.quiet_end) if window else None
    if resume is not None:
        await mark("deferred")
        await worker_enqueue(
            session,
            "notifications.push",
            {"notification_id": str(n.id)},
            dedupe_key=f"push:{n.id}:{resume.isoformat()}",
            available_at=resume,
        )
        return
    if n.kind != "system":
        midnight = datetime.combine(now_local.date(), time(0, 0), tz)
        sent_today = (
            await session.execute(
                text(
                    "select count(*) from app.notifications where recipient_id = :u and kind <> 'system'"
                    " and push_state = 'sent' and pushed_at >= :since"
                ),
                {"u": n.recipient_id, "since": midnight},
            )
        ).scalar_one()
        if sent_today >= DAILY_SOCIAL_PUSH_CAP:
            await mark("skipped")
            return
    names = (
        (
            await session.execute(
                text("select display_name from app.public_profiles where user_id = any(:ids)"),
                {"ids": list(n.actor_ids or [])[:1]},
            )
        )
        .scalars()
        .all()
    )
    body = summary(n.kind, list(names), n.actor_count, dict(n.data or {}))
    if n.kind == "message" and await _preview_opted_in(session, n.recipient_id):
        preview = await _message_preview(session, n.object_ref, n.recipient_id)
        if preview:
            body = f"{body}: {preview}"
    await push.send_to_user(
        session,
        str(n.recipient_id),
        "CookCircle",
        body,
        {"notification_id": str(n.id), "kind": n.kind, "object_ref": n.object_ref},
    )
    await session.execute(
        text("update app.notifications set pushed_at = now(), push_state = 'sent' where id = :i"), {"i": n.id}
    )
    log.info("notification.pushed", kind=n.kind)


JOB_HANDLERS = {"notifications.push": send_push}
TOPIC_HANDLERS = {
    "social.reaction_changed": [on_reaction],
    "social.comment_changed": [on_comment],
    "social.followed": [on_followed],
    "social.follow_requested": [on_follow_requested],
    "social.tagged": [on_tagged],
    "notifications.deliver": [on_deliver],
    "social.circle_invited": [_event_handler("circle", "circle_invited", "circle_id")],
    "social.gathering_invited": [_event_handler("gathering", "gathering_invited", "gathering_id")],
    "social.gathering_changed": [_event_handler("gathering", "gathering_changed", "gathering_id")],
    "social.gathering_promoted": [_event_handler("gathering", "gathering_promoted", "gathering_id")],
    "social.gathering_request": [_event_handler("gathering", "gathering_request", "gathering_id")],
    "social.gathering_cancelled": [_event_handler("gathering", "gathering_cancelled", "gathering_id")],
}
