"""Chat worker handlers (worker role, D-094): realtime broadcast, notifications, retention, scale check.

Broadcasts carry ids and event names only, never message text: clients fetch the text through
the API under RLS (D-191). With no Supabase secret configured the broadcast is a no-op (D-091).
"""

from typing import Any

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.chat import schemas as s
from cookcircle_api.chat.media import purge_chat_media
from cookcircle_api.common.ops import utcnow
from cookcircle_api.notifications.inbox import deliver
from cookcircle_api.settings import get_settings

log = structlog.get_logger()

RETENTION = "12 months"
SCALE_ALERT_AT = 0.8
SCALE_METRIC = "chat.realtime.estimated_peak_connections"


def topic(conversation_id: str) -> str:
    return f"chat:{conversation_id}"


async def _post(url: str, headers: dict[str, str], body: dict[str, Any]) -> None:
    """The only network call in chat; patched in tests (no real network)."""
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(url, json=body, headers=headers)
        response.raise_for_status()


async def broadcast(session: AsyncSession, payload: dict[str, Any]) -> None:
    settings = get_settings()
    if settings.supabase_secret_key is None:
        return
    secret = settings.supabase_secret_key.get_secret_value()
    message = {
        "topic": topic(payload["conversation_id"]),
        "event": payload["event"],
        "payload": {"conversation_id": payload["conversation_id"], **(payload.get("data") or {})},
        "private": True,
    }
    await _post(
        f"{settings.supabase_url.rstrip('/')}/realtime/v1/api/broadcast",
        {"apikey": secret, "Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        {"messages": [message]},
    )


async def on_message_created(session: AsyncSession, payload: dict[str, Any]) -> None:
    """One grouped "New message from …" per conversation burst; muted conversations stay silent."""
    cid, sender = payload["conversation_id"], payload["sender_id"]
    recipients = (
        (
            await session.execute(
                text(
                    "select user_id from app.conversation_members where conversation_id = :c and left_at is null"
                    " and not muted and user_id <> cast(:s as uuid)"
                ),
                {"c": cid, "s": sender},
            )
        )
        .scalars()
        .all()
    )
    for user_id in recipients:
        await deliver(
            session,
            recipient_id=user_id,
            kind="message",
            group_key=f"message:conversation:{cid}",
            object_ref=f"message:{payload['message_id']}",
            actor_id=sender,
            data={"conversation_id": cid},
        )


async def retention(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Messages older than 12 months are deleted (D-071); reports and case evidence remain."""
    expired_media = (
        (
            await session.execute(
                text(
                    "delete from app.messages where created_at < now() - interval '12 months'"
                    " returning media_asset_id"
                )
            )
        )
        .scalars()
        .all()
    )
    await purge_chat_media(session, [m for m in expired_media if m])
    await session.execute(
        text(
            "delete from app.conversations c where coalesce(c.last_message_at, c.created_at)"
            f" < now() - interval '{RETENTION}'"
            " and not exists (select 1 from app.messages m where m.conversation_id = c.id)"
        )
    )


async def scale_metrics(session: AsyncSession) -> s.ScaleOut:
    row = (await session.execute(text("select * from app.chat_scale_counts()"))).one()
    limit = max(1, get_settings().chat_realtime_connection_limit)
    # Conservative: assume every member active in the last day may hold a connection at peak.
    peak = int(row.active_members_24h)
    utilisation = round(peak / limit, 3)
    return s.ScaleOut(
        metric=SCALE_METRIC,
        active_members_24h=int(row.active_members_24h),
        messages_last_hour=int(row.messages_last_hour),
        estimated_peak_connections=peak,
        connection_limit=limit,
        utilisation=utilisation,
        alert=utilisation >= SCALE_ALERT_AT,
        threshold=SCALE_ALERT_AT,
    )


async def scale_check(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Hourly gap 25 trigger: logs an alertable event the observability stack pages on."""
    m = await scale_metrics(session)
    if m.alert:
        log.warning(
            "chat.scale_trigger",
            metric=m.metric,
            value=m.estimated_peak_connections,
            limit=m.connection_limit,
            at=utcnow().isoformat(),
            action="plan a Realtime tier upgrade or a managed chat provider (gap 25)",
        )
    else:
        log.info("chat.scale_ok", metric=m.metric, utilisation=m.utilisation)


JOB_HANDLERS = {"chat.broadcast": broadcast, "chat.retention": retention, "chat.scale_check": scale_check}
TOPIC_HANDLERS = {"chat.message_created": [on_message_created]}
SCHEDULE = [("chat.retention", 24 * 3600), ("chat.scale_check", 3600)]
