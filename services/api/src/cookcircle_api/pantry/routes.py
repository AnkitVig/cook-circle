"""Household pantry: list, add (idempotent, no duplicate lots), correct and remove (FR-03, E04)."""

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.catalog.models import Ingredient
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.pantry import schemas as s
from cookcircle_api.pantry.models import PantryLot
from cookcircle_api.pantry.service import (
    bump_pantry_revision,
    lock_lots_by_id,
    lock_lots_for_ingredients,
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


def _pick_existing(candidates: list[PantryLot], unit: str) -> PantryLot | None:
    """The lot a repeated tap refers to: a non-empty lot, preferring the same unit, oldest first."""
    live = [lot for lot in candidates if lot.presence_state != "empty"]
    if not live:
        return None
    live.sort(key=lambda lot: (lot.unit != unit, lot.created_at, lot.id))
    return live[0]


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
        session, hid = ctx.session, ctx.household_id
        ingredient_ids = sorted({item.ingredient_id for item in body.items})
        found = {
            ing.id: ing
            for ing in (
                await session.execute(select(Ingredient).where(Ingredient.id.in_(ingredient_ids)))
            ).scalars()
        }
        missing = [str(i) for i in ingredient_ids if i not in found]
        if missing:
            raise ApiError(
                422, "unknown_ingredient", "Some ingredients are not in the catalog", extra={"ids": missing}
            )
        # Serialize concurrent adds of the same ingredient (two phones, one double tap) without
        # taking row locks out of the global lots → household order.
        for ingredient_id in ingredient_ids:
            await session.execute(
                text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                {"k": f"pantry:{hid}:{ingredient_id}"},
            )
        lots = await lock_lots_for_ingredients(session, hid, ingredient_ids)
        op_key = f"add:{ctx.user_id}:{idempotency_key}"
        results: list[tuple[str, uuid.UUID]] = []
        changed = created = False
        for item in body.items:
            ing = found[item.ingredient_id]
            unit = item.unit or ing.default_unit
            quantity = q3(item.quantity) if item.quantity is not None else None
            existing = (
                None
                if item.new_lot
                else _pick_existing([lot for lot in lots if lot.ingredient_id == ing.id], unit)
            )
            if existing is not None:
                if existing.quantity is None and quantity is not None:
                    existing.quantity, existing.unit = quantity, unit
                    existing.presence_state = presence_for(quantity)
                    touch(existing)
                    await record_movement(
                        session,
                        household_id=hid,
                        lot=existing,
                        ingredient_id=ing.id,
                        unit=unit,
                        kind="edit",
                        before=None,
                        after=quantity,
                        actor_id=ctx.user_id,
                        operation_key=op_key,
                    )
                    results.append(("amount_filled", existing.id))
                    changed = True
                else:
                    results.append(("existing", existing.id))
                continue
            lot = PantryLot(
                id=uuid.uuid4(),
                household_id=hid,
                ingredient_id=ing.id,
                quantity=quantity,
                unit=unit,
                presence_state=presence_for(quantity),
                location=item.location or "pantry",
                purchased_on=item.purchased_on,
                label_date=item.label_date,
                label_date_type=item.label_date_type,
                opened_on=item.opened_on,
                version=1,
                created_by=ctx.user_id,
            )
            session.add(lot)
            await session.flush()
            lots.append(lot)
            await record_movement(
                session,
                household_id=hid,
                lot=lot,
                ingredient_id=ing.id,
                unit=unit,
                kind="add",
                before=None,
                after=quantity,
                delta=quantity,
                actor_id=ctx.user_id,
                operation_key=op_key,
            )
            results.append(("created", lot.id))
            changed = created = True
        await session.flush()
        revision = (
            await bump_pantry_revision(session, hid, "add")
            if changed
            else await pantry_revision(session, hid)
        )
        by_id = {lot.id: lot for lot in await lots_out(session, hid, [lot_id for _, lot_id in results])}
        out = s.AddResult(
            pantry_revision=revision,
            items=[s.AddedItem.model_validate({"outcome": o, "lot": by_id[i]}) for o, i in results],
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
