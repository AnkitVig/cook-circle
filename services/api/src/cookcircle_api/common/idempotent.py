"""Run a mutation exactly once per Idempotency-Key (constitution V, FR-08 T07/T10).

Wraps `Idempotency` from `common.ops` with two extra guarantees the kitchen routes need:

- A concurrent request with the same key waits for the first one, then replays its stored
  response instead of failing on the primary-key race.
- An `ApiError` raised by the handler rolls back the whole request transaction, so a conflict
  (for example 409 `insufficient_stock`) writes nothing, not even the key claim.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.ops import Idempotency

Handler = Callable[[], Awaitable[tuple[int, Any]]]
Rebuild = Callable[[Any], Awaitable[Any]]


async def run_idempotent(
    session: AsyncSession,
    user_id: uuid.UUID,
    scope: str,
    key: str | None,
    request: Any,
    handler: Handler,
    *,
    stored: Callable[[Any], Any] | None = None,
    rebuild: Rebuild | None = None,
) -> JSONResponse:
    """`stored`/`rebuild` keep sensitive bodies (private diary data) out of `idempotency_keys`:
    only a reference is stored, and a replay re-reads the current row under the caller's RLS."""
    idem = Idempotency(session, user_id, scope, key or "", jsonable_encoder(request))
    try:
        async with session.begin_nested():
            replay = await idem.replay()
    except IntegrityError:
        # Another transaction claimed the same key first; our insert waited for it to commit.
        replay = await idem.replay()
    if replay is not None:
        status, body = replay
        if rebuild is not None:
            body = jsonable_encoder(await rebuild(body))
        return JSONResponse(body, status_code=status, headers={"Idempotent-Replay": "true"})
    status, payload = await handler()
    body = jsonable_encoder(payload)
    await idem.store(status, jsonable_encoder(stored(body)) if stored else body)
    return JSONResponse(body, status_code=status)
