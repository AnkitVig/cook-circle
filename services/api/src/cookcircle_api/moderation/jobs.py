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
        # Hide, never wipe: content is cleared only after a human decision (D-214).
        from cookcircle_api.chat.media import preserve_csam_evidence
        from cookcircle_api.social.jobs import worker_enqueue

        cid = (
            await session.execute(
                text(
                    "update app.messages set hidden_at = coalesce(hidden_at, now()) where id = :i"
                    " returning conversation_id"
                ),
                {"i": target_id},
            )
        ).scalar_one_or_none()
        if cid is not None:
            await worker_enqueue(
                session,
                "chat.broadcast",
                {
                    "conversation_id": str(cid),
                    "event": "message.deleted",
                    "data": {"message_id": str(target_id)},
                },
                dedupe_key=f"chat:urgent:{target_id}",
            )
        if payload.get("reason") == "csam" and payload.get("media_asset_id"):
            await preserve_csam_evidence(session, uuid.UUID(payload["media_asset_id"]), case_id)
    elif target_type in ("profile", "recipe"):
        await place_hold(session, target_type, target_id, owner, "moderation", case_id)


TOPIC_HANDLERS = {
    **rights.TOPIC_HANDLERS,
    "moderation.urgent_report": [on_urgent_report],
}
