"""Household pantry: list, add (idempotent, no duplicate lots), correct and remove (FR-03, E04)."""

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.pantry import schemas as s
from cookcircle_api.pantry.models import PantryLot
from cookcircle_api.pantry.service import (
    add_items,
    bump_pantry_revision,
    lock_lots_by_id,
    lot_out,
    lots_out,
    pantry_revision,
    presence_for,
    q3,
    record_movement,
    require_active_membership,
    touch,
)

router = APIRouter(prefix="/v1", tags=["pantry"])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]


@router.get("/pantry", operation_id="getPantry")
async def get_pantry(ctx: CtxDep) -> s.PantryOut:
    return s.PantryOut(
        pantry_revision=await pantry_revision(ctx.session, ctx.household_id),
        lots=await lots_out(ctx.session, ctx.household_id),
    )


@router.post(
    "/pantry/items",
    operation_id="addPantryItems",
    response_model=s.AddResult,
    status_code=201,
    responses={200: {"model": s.AddResult, "description": "Nothing new: every item already existed"}},
)
async def add_pantry_items(
    ctx: CtxDep, body: s.AddItems, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Add stock. Staples are only ever added when the user sends them explicitly (FR-03)."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        out, created = await add_items(
            ctx.session,
            household_id=ctx.household_id,
            actor_id=ctx.user_id,
            items=body.items,
            operation_key=f"add:{ctx.user_id}:{idempotency_key}",
        )
        return (201 if created else 200), out

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"pantry.add:{ctx.household_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


async def _locked_lot(ctx: CtxDep, lot_id: uuid.UUID) -> PantryLot:
    lots = await lock_lots_by_id(ctx.session, ctx.household_id, [lot_id])
    if not lots:
        raise not_found("Pantry item")
    return lots[0]


async def _stale(ctx: CtxDep, lot: PantryLot) -> ApiError:
    current = jsonable_encoder(await lot_out(ctx.session, ctx.household_id, lot.id))
    return ApiError(
        409,
        "stale_version",
        "Someone else changed this item",
        "Review the current amount and try again.",
        extra={"current": current},
    )


STOCK_FIELDS = {"quantity", "unit"}


@router.patch("/pantry/lots/{lot_id}", operation_id="updatePantryLot")
async def update_pantry_lot(ctx: CtxDep, lot_id: uuid.UUID, body: s.LotPatch) -> s.LotOut:
    """Optimistic correction: `expected_version` must match or the current state is returned (409)."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    lot = await _locked_lot(ctx, lot_id)
    if lot.version != body.expected_version:
        raise await _stale(ctx, lot)
    fields = body.model_fields_set - {"expected_version"}
    if not fields:
        return await lot_out(ctx.session, ctx.household_id, lot.id)
    before_q, before_unit = lot.quantity, lot.unit
    for field in sorted(fields):
        value = getattr(body, field)
        if field == "quantity":
            lot.quantity = q3(value) if value is not None else None
        elif field in ("unit", "location"):
            if value is None:
                raise ApiError(422, "field_required", f"{field} cannot be cleared")
            setattr(lot, field, value)
        else:
            setattr(lot, field, value)
    lot.presence_state = presence_for(lot.quantity)
    touch(lot)
    if fields & STOCK_FIELDS and (lot.quantity != before_q or lot.unit != before_unit):
        same_unit = lot.unit == before_unit
        await record_movement(
            ctx.session,
            household_id=ctx.household_id,
            lot=lot,
            ingredient_id=lot.ingredient_id,
            unit=lot.unit,
            kind="edit",
            before=before_q if same_unit else None,
            after=lot.quantity,
            actor_id=ctx.user_id,
            operation_key=f"edit:{lot.id}:v{lot.version}",
        )
    await ctx.session.flush()
    await bump_pantry_revision(ctx.session, ctx.household_id, "edit")
    return await lot_out(ctx.session, ctx.household_id, lot.id)


@router.delete("/pantry/lots/{lot_id}", operation_id="deletePantryLot", status_code=204)
async def delete_pantry_lot(
    ctx: CtxDep,
    lot_id: uuid.UUID,
    expected_version: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    lot = await _locked_lot(ctx, lot_id)
    if expected_version is not None and lot.version != expected_version:
        raise await _stale(ctx, lot)
    await record_movement(
        ctx.session,
        household_id=ctx.household_id,
        lot=lot,
        ingredient_id=lot.ingredient_id,
        unit=lot.unit,
        kind="remove",
        before=lot.quantity,
        after=Decimal(0) if lot.quantity is not None else None,
        actor_id=ctx.user_id,
        operation_key=f"remove:{lot.id}",
    )
    await ctx.session.flush()
    # The movement keeps the ingredient and amount; its lot reference becomes NULL (FK SET NULL).
    await ctx.session.delete(lot)
    await ctx.session.flush()
    await bump_pantry_revision(ctx.session, ctx.household_id, "remove")
    return Response(status_code=204)
