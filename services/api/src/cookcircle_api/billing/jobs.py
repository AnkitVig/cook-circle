"""Worker job that applies recorded RevenueCat events (idempotent: processed_at guards replays)."""

from typing import Any

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.billing.service import apply_event

log = structlog.get_logger()


async def apply_billing_event(session: AsyncSession, payload: dict[str, Any]) -> None:
    row = (
        await session.execute(
            text(
                "select event_id, payload, processed_at from app.billing_events where event_id = :e for update"
            ),
            {"e": payload["event_id"]},
        )
    ).first()
    if row is None or row.processed_at is not None:
        return
    outcome = await apply_event(session, dict(row.payload))
    await session.execute(
        text("update app.billing_events set processed_at = now(), outcome = :o where event_id = :e"),
        {"o": outcome, "e": row.event_id},
    )
    log.info("billing.event_applied", type=row.payload.get("type"), outcome=outcome)


JOB_HANDLERS = {"billing.apply_event": apply_billing_event}
