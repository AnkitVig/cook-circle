"""Private intake diary: log portions and manual food, amend with revisions, day totals (FR-09, E06).

Intake is private to the caller (constitution II): every query is scoped to `ctx.user_id` and
RLS enforces the same. Logging a portion never touches the pantry (constitution I); it only
reduces the shared batch's `portions_remaining`.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Body, Header, Query, Response
from fastapi.responses import JSONResponse
from pydantic_core import to_jsonable_python
from sqlalchemy import select

from cookcircle_api.auth.deps import Ctx, CtxDep
from cookcircle_api.catalog.models import FoodSource, RecipeVersion
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ops import utcnow
from cookcircle_api.cooking.models import CookEvent
from cookcircle_api.identity.models import Profile
from cookcircle_api.intake import schemas as s
from cookcircle_api.intake.models import IntakeEntry, IntakeRevision
from cookcircle_api.intake.service import (
    MANUAL_FIELDS,
    day_totals,
    local_date_for,
    manual_snapshot,
    manual_values,
    portion_snapshot,
)
from cookcircle_api.nutrition.engine import food_amount_snapshot
from cookcircle_api.pantry.service import require_active_membership

router = APIRouter(prefix="/v1", tags=["intake"])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]


async def _time_zone(ctx: Ctx) -> str:
    tz = (await ctx.session.execute(select(Profile.time_zone).where(Profile.id == ctx.user_id))).scalar()
    return tz or "UTC"


def _out(entry: IntakeEntry) -> s.IntakeOut:
    return s.IntakeOut.model_validate(
        {
            "id": entry.id,
            "kind": entry.entry_kind,
            "label": entry.label,
            "quantity": entry.quantity,
            "unit": entry.unit,
            "meal_slot": entry.meal_slot,
            "consumed_at": entry.consumed_at,
            "local_date": entry.local_date,
            "time_zone": entry.time_zone,
            "cook_event_id": entry.cook_event_id,
            "status": entry.status,
            "nutrition": entry.nutrition_snapshot,
            "created_at": entry.created_at,
        }
    )


async def _lock_cook(ctx: Ctx, cook_event_id: uuid.UUID) -> CookEvent | None:
    """Shared batch row, locked: portions are a household resource (constitution V)."""
    return (
        await ctx.session.execute(
            select(CookEvent)
            .where(CookEvent.id == cook_event_id, CookEvent.household_id == ctx.household_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


def _exceeds(remaining: Decimal) -> ApiError:
    return ApiError(
        409,
        "portion_exceeds_batch",
        "That's more than what's left of this batch",
        extra={"portions_remaining": str(remaining)},
    )


async def _portion_snapshot(ctx: Ctx, cook: CookEvent, portions: Decimal) -> dict[str, Any]:
    return portion_snapshot(
        cook.nutrition_snapshot,
        portions,
        cook_event_id=cook.id,
        recipe_version_id=cook.recipe_version_id,
    )


@router.post(
    "/intake",
    operation_id="logIntake",
    response_model=s.IntakeOut,
    status_code=201,
    responses={
        409: {"description": "portion_exceeds_batch or cook_undone"},
        422: {"description": "no_conversion: log this food in grams"},
    },
)
async def log_intake(
    ctx: CtxDep,
    body: Annotated[s.IntakeIn, Body()],
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    async def handler() -> tuple[int, Any]:
        tz = await _time_zone(ctx)
        consumed_at = body.consumed_at or utcnow()
        local_date = body.local_date or local_date_for(consumed_at, tz)
        if isinstance(body, s.CookPortionIn):
            await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
            cook = await _lock_cook(ctx, body.cook_event_id)
            if cook is None:
                raise not_found("Cook")
            if cook.status != "confirmed":
                raise ApiError(409, "cook_undone", "This cook was undone, so it can't be logged")
            if body.portions > cook.portions_remaining:
                raise _exceeds(cook.portions_remaining)
            cook.portions_remaining = cook.portions_remaining - body.portions
            title = (
                await ctx.session.execute(
                    select(RecipeVersion.title).where(RecipeVersion.id == cook.recipe_version_id)
                )
            ).scalar()
            entry = IntakeEntry(
                id=uuid.uuid4(),
                user_id=ctx.user_id,
                entry_kind="cook_portion",
                cook_event_id=cook.id,
                label=title or "Home-cooked meal",
                quantity=body.portions,
                unit="serving",
                nutrition_snapshot=await _portion_snapshot(ctx, cook, body.portions),
            )
        elif isinstance(body, s.CatalogFoodIn):
            # Reviewed catalog food (E06-T04): nutrients for the amount via the nutrition engine,
            # frozen as this entry's snapshot. Never touches the pantry (constitution I).
            snapshot = await food_amount_snapshot(ctx.session, body.food_source_id, body.amount, body.unit)
            label = (
                await ctx.session.execute(
                    select(FoodSource.description).where(FoodSource.id == body.food_source_id)
                )
            ).scalar_one()
            entry = IntakeEntry(
                id=uuid.uuid4(),
                user_id=ctx.user_id,
                entry_kind="catalog_food",
                food_source_id=body.food_source_id,
                label=label,
                quantity=body.amount,
                unit=body.unit,
                nutrition_snapshot=snapshot,
            )
        else:
            assert isinstance(body, s.ManualIn)
            entry = IntakeEntry(
                id=uuid.uuid4(),
                user_id=ctx.user_id,
                entry_kind="manual",
                label=body.label,
                quantity=Decimal(1),
                unit="serving",
                nutrition_snapshot=manual_snapshot({f: getattr(body, f) for f in MANUAL_FIELDS}),
            )
        entry.meal_slot = body.meal_slot
        entry.consumed_at = consumed_at
        entry.local_date = local_date
        entry.time_zone = tz
        entry.status = "active"
        entry.operation_key = idempotency_key or ""
        ctx.session.add(entry)
        await ctx.session.flush()
        await ctx.session.refresh(entry)  # same normalized values a replay will read back
        return 201, _out(entry)

    async def rebuild(stored: Any) -> s.IntakeOut:
        entry = (
            await ctx.session.execute(
                select(IntakeEntry).where(
                    IntakeEntry.id == uuid.UUID(stored["id"]), IntakeEntry.user_id == ctx.user_id
                )
            )
        ).scalar_one_or_none()
        if entry is None:
            raise not_found("Diary entry")
        return _out(entry)

    # Only the entry id is kept in idempotency_keys; diary content is never duplicated there.
    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        "intake.log",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
        stored=lambda out: {"id": out["id"]},
        rebuild=rebuild,
    )


async def _is_member(ctx: Ctx) -> bool:
    try:
        await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    except ApiError:
        return False
    return True


async def _own_entry(ctx: Ctx, entry_id: uuid.UUID) -> IntakeEntry:
    entry = (
        await ctx.session.execute(
            select(IntakeEntry)
            .where(IntakeEntry.id == entry_id, IntakeEntry.user_id == ctx.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if entry is None or entry.status != "active":
        raise not_found("Diary entry")
    return entry


def _state(entry: IntakeEntry) -> dict[str, Any]:
    # pydantic keeps Decimal as an exact string (FastAPI's encoder would turn it into a float).
    state: dict[str, Any] = to_jsonable_python(
        {
            "label": entry.label,
            "quantity": entry.quantity,
            "meal_slot": entry.meal_slot,
            "consumed_at": entry.consumed_at,
            "local_date": entry.local_date,
            "status": entry.status,
            "nutrition_snapshot": entry.nutrition_snapshot,
        }
    )
    return state


@router.patch("/intake/{entry_id}", operation_id="updateIntake")
async def update_intake(ctx: CtxDep, entry_id: uuid.UUID, body: s.IntakePatch) -> s.IntakeOut:
    """Amend your own entry. The previous state is kept in `intake_revisions` (FR-09)."""
    entry = await _own_entry(ctx, entry_id)
    fields = body.model_fields_set - {"reason"}
    if not fields:
        return _out(entry)
    previous = _state(entry)
    nutrient_fields = fields & set(MANUAL_FIELDS)
    if nutrient_fields and entry.entry_kind != "manual":
        raise ApiError(422, "not_editable", "Nutrients can only be edited on manual entries")
    if "portions" in fields:
        if entry.entry_kind != "cook_portion" or body.portions is None:
            raise ApiError(422, "not_editable", "Portions can only be changed on a cooked-batch entry")
        cook = None
        if entry.cook_event_id:
            await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
            cook = await _lock_cook(ctx, entry.cook_event_id)
        if cook is None:
            raise ApiError(409, "cook_unavailable", "The batch for this entry is no longer available")
        if cook.status != "confirmed":
            raise ApiError(409, "cook_undone", "This cook was undone, so its portions can't change")
        delta = body.portions - entry.quantity
        if delta > cook.portions_remaining:
            raise _exceeds(cook.portions_remaining)
        cook.portions_remaining = min(cook.servings_made, cook.portions_remaining - delta)
        entry.quantity = body.portions
        entry.nutrition_snapshot = await _portion_snapshot(ctx, cook, body.portions)
    if nutrient_fields:
        values = manual_values(entry.nutrition_snapshot)
        for field in nutrient_fields:
            values[field] = getattr(body, field)
        entry.nutrition_snapshot = manual_snapshot(values)
    if "label" in fields and body.label is not None:
        entry.label = body.label
    if "meal_slot" in fields:
        entry.meal_slot = body.meal_slot
    if "consumed_at" in fields and body.consumed_at is not None:
        entry.consumed_at = body.consumed_at
        entry.time_zone = await _time_zone(ctx)
        if "local_date" not in fields:
            entry.local_date = local_date_for(body.consumed_at, entry.time_zone)
    if "local_date" in fields and body.local_date is not None:
        entry.local_date = body.local_date
    ctx.session.add(
        IntakeRevision(
            intake_entry_id=entry.id,
            actor_id=ctx.user_id,
            previous=previous,
            new=_state(entry),
            reason=body.reason,
        )
    )
    await ctx.session.flush()
    return _out(entry)


@router.delete("/intake/{entry_id}", operation_id="deleteIntake", status_code=204)
async def delete_intake(ctx: CtxDep, entry_id: uuid.UUID) -> Response:
    """Tombstone with a revision; an uneaten portion goes back to the batch."""
    entry = await _own_entry(ctx, entry_id)
    previous = _state(entry)
    if entry.entry_kind == "cook_portion" and entry.cook_event_id:
        # Returning portions writes the shared batch only while still a member (T13); a former
        # member can still delete their own entry, the batch is simply left as is.
        cook = await _lock_cook(ctx, entry.cook_event_id) if await _is_member(ctx) else None
        if cook is not None and cook.status == "confirmed":
            cook.portions_remaining = min(cook.servings_made, cook.portions_remaining + entry.quantity)
    entry.status = "deleted"
    ctx.session.add(
        IntakeRevision(
            intake_entry_id=entry.id,
            actor_id=ctx.user_id,
            previous=previous,
            new=_state(entry),
            reason="deleted",
        )
    )
    await ctx.session.flush()
    return Response(status_code=204)


async def _day(ctx: Ctx, day: date | None) -> tuple[date, list[IntakeEntry]]:
    if day is None:
        day = local_date_for(utcnow(), await _time_zone(ctx))
    rows = (
        (
            await ctx.session.execute(
                select(IntakeEntry)
                .where(
                    IntakeEntry.user_id == ctx.user_id,
                    IntakeEntry.local_date == day,
                    IntakeEntry.status == "active",
                )
                .order_by(IntakeEntry.consumed_at, IntakeEntry.id)
            )
        )
        .scalars()
        .all()
    )
    return day, list(rows)


DateQuery = Annotated[date | None, Query(alias="date", description="Local diary day; defaults to today")]


@router.get("/me/intake", operation_id="listMyIntake")
async def list_my_intake(ctx: CtxDep, day: DateQuery = None) -> list[s.IntakeOut]:
    _, entries = await _day(ctx, day)
    return [_out(e) for e in entries]


@router.get("/me/intake/summary", operation_id="getMyIntakeSummary")
async def my_intake_summary(ctx: CtxDep, day: DateQuery = None) -> s.DaySummary:
    """Totals of active entries for the day, based on logged food only; partial data is flagged (T49)."""
    the_day, entries = await _day(ctx, day)
    totals = day_totals([e.nutrition_snapshot for e in entries])
    return s.DaySummary(
        date=the_day,
        entries=len(entries),
        is_partial=any(missing for _, _, missing in totals.values()),
        nutrients={
            code: s.NutrientTotal(total=total, known_entries=known, incomplete_entries=missing)
            for code, (total, known, missing) in totals.items()
        },
    )
