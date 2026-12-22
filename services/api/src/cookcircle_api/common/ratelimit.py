"""Fixed-window rate limits in Postgres behind an interface (D-033, gap 3)."""

import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import utcnow


@dataclass(frozen=True)
class Limit:
    name: str
    window_seconds: int
    max_requests: int


LIMITS = {
    "auth.otp.send": Limit("auth.otp.send", 15 * 60, 5),
    "household.invite": Limit("household.invite", 24 * 3600, 20),
    "invite.accept": Limit("invite.accept", 3600, 10),
    "recommendations": Limit("recommendations", 60, 10),
    "ai.calls": Limit("ai.calls", 24 * 3600, 100),
    "api.global": Limit("api.global", 60, 300),
    "social.write": Limit("social.write", 60, 30),
    "social.invite": Limit("social.invite", 3600, 30),
    "social.redeem": Limit("social.redeem", 3600, 20),
    "chat.message": Limit("chat.message", 60, 40),
    "media.upload": Limit("media.upload", 3600, 60),
    "report": Limit("report", 3600, 20),
    "barcode.lookup": Limit("barcode.lookup", 3600, 120),
    # Open Food Facts asks for at most 100 product reads per minute from one client.
    "openfoodfacts.global": Limit("openfoodfacts.global", 60, 90),
    "receipt.upload": Limit("receipt.upload", 24 * 3600, 30),
}


class RateLimiter(Protocol):
    async def hit(self, limit: Limit, subject: str) -> tuple[bool, int]: ...


class PostgresRateLimiter:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def hit(self, limit: Limit, subject: str) -> tuple[bool, int]:
        """Count one request. Returns (allowed, seconds until the window resets)."""
        now = utcnow()
        epoch = now.timestamp()
        start = datetime.fromtimestamp(epoch - (epoch % limit.window_seconds), tz=now.tzinfo)
        count = (
            await self.session.execute(
                text(
                    "insert into app.rate_limit_counters (key, window_start, count) values (:k, :w, 1)"
                    " on conflict (key, window_start) do update"
                    " set count = app.rate_limit_counters.count + 1 returning count"
                ),
                {"k": f"{limit.name}:{subject}", "w": start},
            )
        ).scalar_one()
        retry_after = math.ceil(limit.window_seconds - (epoch - start.timestamp()))
        return count <= limit.max_requests, retry_after


async def enforce(session: AsyncSession, name: str, subject: str) -> None:
    limit = LIMITS[name]
    allowed, retry_after = await PostgresRateLimiter(session).hit(limit, subject)
    if not allowed:
        raise ApiError(
            429,
            "rate_limited",
            "Too many requests, please try again shortly",
            retryable=True,
            headers={"Retry-After": str(retry_after)},
        )


async def would_exceed(session: AsyncSession, name: str, subject: str) -> bool:
    """For soft limits (e.g. AI calls fall back to deterministic instead of erroring)."""
    allowed, _ = await PostgresRateLimiter(session).hit(LIMITS[name], subject)
    return not allowed


async def exceeded_in_own_transaction(
    name: str, subject: str, *, user_id: uuid.UUID | None = None, worker: bool = False
) -> bool:
    """Count one hit in a short transaction that commits immediately.

    Use before an outbound network call (Open Food Facts, an AI provider): the counter row lock
    is released before the call starts, so no lock is held across the network (constitution V).
    """
    from cookcircle_api.db import scoped_session, worker_engine

    async with scoped_session(user_id, engine=worker_engine() if worker else None) as session:
        return await would_exceed(session, name, subject)
