"""Leftover batches (C2-D): cooked portions kept for later.

Leftovers come from a cook batch's remaining portions and are separate from raw ingredients:
nothing here reads or writes pantry lots, movements or the pantry revision. Storing leftovers is
not eating them either; intake stays a separate, private action (constitution I and II).

Lock order: membership (FOR SHARE, in the route) → cook row (FOR UPDATE) → leftover rows. Intake
takes membership → cook row too, so the two never deadlock.
"""

import uuid
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.ops import utcnow
from cookcircle_api.cooking.models import CookEvent
from cookcircle_api.pantry.service import household_today
from cookcircle_api.planning import schemas as s
from cookcircle_api.planning.models import LeftoverBatch

ZERO = Decimal("0.00")


async def _lock_cook(session: AsyncSession, household_id: uuid.UUID, cook_event_id: uuid.UUID) -> CookEvent:
    cook = (
        await session.execute(
            select(CookEvent)
            .where(CookEvent.id == cook_event_id, CookEvent.household_id == household_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if cook is None:
        raise not_found("Cook")
    return cook


async def _stored(
    session: AsyncSession, cook_event_id: uuid.UUID, exclude: uuid.UUID | None = None
) -> Decimal:
    stmt = select(func.coalesce(func.sum(LeftoverBatch.portions), 0)).where(
        LeftoverBatch.cook_event_id == cook_event_id, LeftoverBatch.status == "active"
    )
    if exclude is not None:
        stmt = stmt.where(LeftoverBatch.id != exclude)
    return Decimal((await session.execute(stmt)).scalar_one())


def _exceeds(available: Decimal) -> ApiError:
    return ApiError(
        409,
        "portions_exceed_batch",
        "That's more than is left of this batch",
        extra={"available_portions": str(max(available, ZERO))},
    )


async def create(
    session: AsyncSession, *, household_id: uuid.UUID, actor_id: uuid.UUID, body: s.LeftoverCreate
) -> s.LeftoverOut:
    cook = await _lock_cook(session, household_id, body.cook_event_id)
    if cook.status != "confirmed":
        raise ApiError(409, "cook_undone", "This cook was undone")
    free = cook.portions_remaining - await _stored(session, cook.id)
    portions = body.portions if body.portions is not None else free
    if portions <= 0 or portions > free:
        raise _exceeds(free)
    batch = LeftoverBatch(
        id=uuid.uuid4(),
        household_id=household_id,
        cook_event_id=cook.id,
        portions=portions,
        location=body.location,
        stored_on=body.stored_on or await household_today(session, household_id),
        use_by_hint=body.use_by_hint,
        status="active",
        version=1,
        created_by=actor_id,
    )
    session.add(batch)
    await session.flush()
    return (await views(session, household_id, ids=[batch.id]))[0]


async def _lock_batch(session: AsyncSession, household_id: uuid.UUID, batch_id: uuid.UUID) -> LeftoverBatch:
    # Lock the cook first (shared order), then the batch.
    cook_id = (
        await session.execute(
            select(LeftoverBatch.cook_event_id).where(
                LeftoverBatch.id == batch_id, LeftoverBatch.household_id == household_id
            )
        )
    ).scalar_one_or_none()
    if cook_id is None:
        raise not_found("Leftovers")
    await _lock_cook(session, household_id, cook_id)
    batch = (
        await session.execute(
            select(LeftoverBatch)
            .where(LeftoverBatch.id == batch_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return batch


async def update(
    session: AsyncSession, *, household_id: uuid.UUID, batch_id: uuid.UUID, body: s.LeftoverPatch
) -> s.LeftoverOut:
    batch = await _lock_batch(session, household_id, batch_id)
    if batch.version != body.expected_version:
        current = (await views(session, household_id, ids=[batch.id]))[0]
        raise ApiError(
            409,
            "stale_version",
            "Someone else changed these leftovers",
            extra={"current": current.model_dump(mode="json")},
        )
    if batch.status != "active":
        raise ApiError(409, "leftovers_closed", "These leftovers were already finished or discarded")
    fields = body.model_fields_set - {"expected_version"}
    if "portions" in fields and body.portions is not None:
        cook = await session.get(CookEvent, batch.cook_event_id)
        assert cook is not None
        free = cook.portions_remaining - await _stored(session, cook.id, exclude=batch.id)
        if body.portions > batch.portions and body.portions > free:
            raise _exceeds(free)
        batch.portions = body.portions
        if body.portions == 0:
            batch.status = "finished"
    if "location" in fields and body.location is not None:
        batch.location = body.location
    if "use_by_hint" in fields:
        batch.use_by_hint = body.use_by_hint
    batch.version += 1
    batch.updated_at = utcnow()
    await session.flush()
    return (await views(session, household_id, ids=[batch.id]))[0]


async def discard(session: AsyncSession, *, household_id: uuid.UUID, batch_id: uuid.UUID) -> s.LeftoverOut:
    batch = await _lock_batch(session, household_id, batch_id)
    if batch.status == "active":
        batch.status = "discarded"
        batch.version += 1
        batch.updated_at = utcnow()
        await session.flush()
    return (await views(session, household_id, ids=[batch.id]))[0]


async def views(
    session: AsyncSession,
    household_id: uuid.UUID,
    *,
    ids: list[uuid.UUID] | None = None,
    include_closed: bool = False,
) -> list[s.LeftoverOut]:
    where = ["b.household_id = :h"]
    params: dict[str, object] = {"h": household_id}
    if ids is not None:
        where.append("b.id = any(:ids)")
        params["ids"] = ids
    elif not include_closed:
        where.append("b.status = 'active'")
    rows = (
        await session.execute(
            text(
                "select b.id, b.cook_event_id, v.recipe_id, coalesce(v.title, 'Recipe') as title, v.emoji,"
                " b.portions, b.location, b.stored_on, b.use_by_hint, b.status, b.version, b.created_at,"
                " b.updated_at from app.leftover_batches b"
                " join app.cook_events c on c.id = b.cook_event_id"
                " left join app.recipe_versions v on v.id = c.recipe_version_id"
                f" where {' and '.join(where)}"
                " order by b.stored_on, b.created_at, b.id limit 200"
            ),
            params,
        )
    ).all()
    return [s.LeftoverOut.model_validate(dict(r._mapping)) for r in rows]
