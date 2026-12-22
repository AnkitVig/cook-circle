"""Helpers that every module uses inside its own transaction."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.models import IdempotencyKey


def utcnow() -> datetime:
    return datetime.now(UTC)


async def emit(
    session: AsyncSession,
    topic: str,
    payload: dict[str, Any],
    *,
    user_id: uuid.UUID | None = None,
    household_id: uuid.UUID | None = None,
) -> None:
    """Record a domain event in the caller's transaction (transactional outbox).

    Plain INSERT without RETURNING: the API role can append but never read the outbox.
    """
    await session.execute(
        text(
            "insert into app.outbox_events (topic, payload, user_id, household_id)"
            " values (:t, cast(:p as jsonb), :u, :h)"
        ),
        {"t": topic, "p": json.dumps(payload, default=str), "u": user_id, "h": household_id},
    )


async def enqueue(
    session: AsyncSession,
    kind: str,
    payload: dict[str, Any],
    *,
    dedupe_key: str | None = None,
    delay: timedelta | None = None,
) -> None:
    await session.execute(
        text("select app.enqueue_job(:k, cast(:p as jsonb), :d, :a)"),
        {
            "k": kind,
            "p": json.dumps(payload, default=str),
            "d": dedupe_key,
            # No delay: let the database stamp it (worker due-checks use the database clock too).
            "a": utcnow() + delay if delay else None,
        },
    )


async def audit(
    session: AsyncSession,
    *,
    actor_id: uuid.UUID | None,
    role: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    delta: dict[str, Any] | None = None,
) -> None:
    await session.execute(
        text(
            "insert into app.audit_events (actor_id, role, action, resource_type, resource_id, delta)"
            " values (:a, :r, :act, :rt, :rid, cast(:d as jsonb))"
        ),
        {
            "a": actor_id,
            "r": role,
            "act": action,
            "rt": resource_type,
            "rid": resource_id,
            "d": json.dumps(delta or {}, default=str),
        },
    )


def request_hash(body: Any) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


class Idempotency:
    """Claim an idempotency key for a mutation (constitution V).

    Same key + same request returns the stored response; same key + different request is a 422.
    """

    TTL = timedelta(hours=24)

    def __init__(self, session: AsyncSession, user_id: uuid.UUID, scope: str, key: str, body: Any) -> None:
        if not key or len(key) > 128:
            raise ApiError(400, "idempotency_key_required", "An Idempotency-Key header is required")
        self.session, self.user_id, self.scope, self.key = session, user_id, scope, key
        self.hash = request_hash(body)

    async def replay(self) -> tuple[int, Any] | None:
        row = (
            await self.session.execute(
                select(IdempotencyKey)
                .where(
                    IdempotencyKey.user_id == self.user_id,
                    IdempotencyKey.route_scope == self.scope,
                    IdempotencyKey.key == self.key,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is not None and row.expires_at <= utcnow():
            # An expired key is forgotten, never replayed (stale responses must not resurface).
            await self.session.delete(row)
            await self.session.flush()
            row = None
        if row is None:
            self.session.add(
                IdempotencyKey(
                    user_id=self.user_id,
                    route_scope=self.scope,
                    key=self.key,
                    request_hash=self.hash,
                    expires_at=utcnow() + self.TTL,
                )
            )
            await self.session.flush()
            return None
        if row.request_hash != self.hash:
            raise ApiError(
                422, "idempotency_key_reused", "This Idempotency-Key was used for a different request"
            )
        if row.response_status is None:
            raise ApiError(
                409, "request_in_progress", "This request is still being processed", retryable=True
            )
        return row.response_status, row.response_body

    async def store(self, status: int, body: Any) -> None:
        await self.session.execute(
            text(
                "update app.idempotency_keys set response_status = :s, response_body = cast(:b as jsonb)"
                " where user_id = :u and route_scope = :r and key = :k"
            ),
            {
                "s": status,
                "b": json.dumps(body, default=str),
                "u": self.user_id,
                "r": self.scope,
                "k": self.key,
            },
        )
