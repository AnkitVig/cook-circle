"""Hourly retention housekeeping (worker). Bounded retention for operational data (§11)."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

RETENTION = [
    "delete from app.idempotency_keys where expires_at < now()",
    "delete from app.rate_limit_counters where window_start < now() - interval '2 days'",
    "delete from app.outbox_events where processed_at < now() - interval '7 days'",
    "delete from app.jobs where status = 'done' and created_at < now() - interval '30 days'",
    "delete from app.attestation_challenges where expires_at < now() - interval '1 day'",
    "delete from app.age_gate_blocks where blocked_until < now()",
    "delete from app.recommendation_sessions where expires_at < now() - interval '400 days'",
]


async def purge_expired(session: AsyncSession, payload: dict[str, Any]) -> None:
    for statement in RETENTION:
        await session.execute(text(statement))


JOB_HANDLERS = {"ops.housekeeping": purge_expired}
SCHEDULE = [("ops.housekeeping", 3600)]
