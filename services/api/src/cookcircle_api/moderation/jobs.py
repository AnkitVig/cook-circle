"""Worker handlers for trust and safety (worker role, D-094). Idempotent."""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.moderation import rights
from cookcircle_api.moderation.service import place_hold


async def on_urgent_report(session: AsyncSession, payload: dict[str, Any]) -> None:
    """CSAM and self-harm reports hide the target at once, pending human review."""
    target_type, target_id = payload["target_type"], uuid.UUID(payload["target_id"])
    owner = uuid.UUID(payload["owner_id"]) if payload.get("owner_id") else None
    case_id = uuid.UUID(payload["case_id"]) if payload.get("case_id") else None
    if target_type == "post":
        await session.execute(
            text(
                "update app.public_activities set status = 'hidden_by_moderation' where id = :i and status = 'active'"
            ),
            {"i": target_id},
        )
    elif target_type == "comment":
        await session.execute(
            text(
                "update app.activity_comments set status = 'hidden_by_moderation' where id = :i and status = 'active'"
            ),
            {"i": target_id},
        )
    elif target_type == "message":
        await session.execute(
            text(
                "update app.messages set body = null, media_asset_id = null,"
                " deleted_at = coalesce(deleted_at, now()) where id = :i"
            ),
            {"i": target_id},
        )
    elif target_type in ("profile", "recipe"):
        await place_hold(session, target_type, target_id, owner, "moderation", case_id)


TOPIC_HANDLERS = {
    **rights.TOPIC_HANDLERS,
    "moderation.urgent_report": [on_urgent_report],
}
