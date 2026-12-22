"""Pantry primitives shared by the pantry, cooking and (later) receipt modules (FR-03, §8).

Every function runs inside the caller's request transaction. Lock order for stock mutations is
always: membership row (FOR SHARE) → pantry lots by id → household row (revision bump). Keeping
one order everywhere is what makes concurrent cooks, edits and undos deadlock-free.
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Select, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.catalog.models import Ingredient
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import emit, utcnow
from cookcircle_api.identity.models import Household
from cookcircle_api.pantry.models import InventoryMovement, PantryLot
from cookcircle_api.pantry.schemas import AddedItem, AddItem, AddResult, IngredientRef, LotOut

QUANT = Decimal("0.001")
LABEL_DATE_SOON_DAYS = 3
SHELF_LIFE_SOON_DAYS = 2


def q3(value: Decimal) -> Decimal:
    """Quantities are Numeric(12, 3); quantize once so comparisons are exact."""
    return value.quantize(QUANT)


def presence_for(quantity: Decimal | None) -> str:
    if quantity is None:
        return "unknown_amount"
    return "empty" if quantity == 0 else "present"


async def require_active_membership(
    session: AsyncSession, household_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    """Re-check membership under a row lock so a concurrent removal cannot race a stock write (T13).

    `FOR SHARE` blocks `remove_member` until this transaction ends; if the removal committed
    first, the re-evaluated row no longer matches and the mutation is refused.
    """
    row = (
        await session.execute(
            text(
                "select 1 from app.household_members"
                " where household_id = :h and user_id = :u and status = 'active' for share"
            ),
            {"h": household_id, "u": user_id},
        )
    ).first()
    if row is None:
        raise ApiError(403, "not_a_member", "You're no longer a member of this household")


async def bump_pantry_revision(session: AsyncSession, household_id: uuid.UUID, reason: str) -> int:
    revision = (
        await session.execute(
            text(
                "update app.households set pantry_revision = pantry_revision + 1"
                " where id = :h returning pantry_revision"
            ),
            {"h": household_id},
        )
    ).scalar_one()
    await emit(
        session,
        "pantry.changed",
        {"household_id": str(household_id), "pantry_revision": revision, "reason": reason},
        household_id=household_id,
    )
    return int(revision)


async def pantry_revision(session: AsyncSession, household_id: uuid.UUID) -> int:
    # Raw read: the ORM identity map would return a stale value after `bump_pantry_revision`.
    value = (
        await session.execute(
            text("select pantry_revision from app.households where id = :h"), {"h": household_id}
        )
    ).scalar_one_or_none()
    return int(value or 0)


async def record_movement(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    lot: PantryLot | None,
    ingredient_id: uuid.UUID,
    unit: str,
    kind: str,
    before: Decimal | None,
    after: Decimal | None,
    actor_id: uuid.UUID,
    operation_key: str,
    delta: Decimal | None = None,
    cook_event_id: uuid.UUID | None = None,
    reverses_id: uuid.UUID | None = None,
) -> InventoryMovement:
    """Append-only stock log. The delta is null whenever either side of the change is unknown."""
    if delta is None and before is not None and after is not None:
        delta = after - before
    movement = InventoryMovement(
        id=uuid.uuid4(),
        household_id=household_id,
        pantry_lot_id=lot.id if lot else None,
        ingredient_id=ingredient_id,
        quantity_delta=delta,
        unit=unit,
        kind=kind,
        before_quantity=before,
        after_quantity=after,
        cook_event_id=cook_event_id,
        actor_id=actor_id,
        operation_key=operation_key,
        reverses_id=reverses_id,
    )
    session.add(movement)
    return movement


def _lots_query(household_id: uuid.UUID) -> Select[PantryLot]:
    return (
        select(PantryLot)
        .where(PantryLot.household_id == household_id)
        .order_by(PantryLot.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def lock_lots_for_ingredients(
    session: AsyncSession, household_id: uuid.UUID, ingredient_ids: Iterable[uuid.UUID]
) -> list[PantryLot]:
    """`SELECT … FOR UPDATE` the household's lots for these ingredients, in stable id order."""
    ids = sorted(set(ingredient_ids))
    if not ids:
        return []
    stmt = _lots_query(household_id).where(PantryLot.ingredient_id.in_(ids))
    return list((await session.execute(stmt)).scalars().all())


async def lock_lots_by_id(
    session: AsyncSession, household_id: uuid.UUID, lot_ids: Iterable[uuid.UUID]
) -> list[PantryLot]:
    ids = sorted(set(lot_ids))
    if not ids:
        return []
    stmt = _lots_query(household_id).where(PantryLot.id.in_(ids))
    return list((await session.execute(stmt)).scalars().all())


def _zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


async def household_today(session: AsyncSession, household_id: uuid.UUID) -> date:
    hh = await session.get(Household, household_id)
    return utcnow().astimezone(_zone(hh.time_zone if hh else None)).date()


def use_soon_hint(
    *,
    presence_state: str,
    label_date: date | None,
    created_at: datetime,
    use_soon_days: int | None,
    today: date,
) -> bool:
    """A priority heuristic, never a safety claim (FR-03). Empty lots are never "use soon"."""
    if presence_state == "empty":
        return False
    if label_date is not None and label_date <= today + timedelta(days=LABEL_DATE_SOON_DAYS):
        return True
    if use_soon_days is not None:
        typical_end = created_at.date() + timedelta(days=use_soon_days)
        return typical_end <= today + timedelta(days=SHELF_LIFE_SOON_DAYS)
    return False


async def lots_out(
    session: AsyncSession, household_id: uuid.UUID, lot_ids: Sequence[uuid.UUID] | None = None
) -> list[LotOut]:
    stmt = (
        select(PantryLot, Ingredient)
        .outerjoin(Ingredient, Ingredient.id == PantryLot.ingredient_id)
        .where(PantryLot.household_id == household_id)
        .order_by(PantryLot.created_at, PantryLot.id)
    )
    if lot_ids is not None:
        if not lot_ids:
            return []
        stmt = stmt.where(PantryLot.id.in_(list(lot_ids)))
    today = await household_today(session, household_id)
    out: list[LotOut] = []
    for lot, ing in (await session.execute(stmt)).all():
        out.append(
            LotOut.model_validate(
                {
                    "id": lot.id,
                    "ingredient": IngredientRef(
                        id=lot.ingredient_id,
                        slug=ing.slug if ing else None,
                        name=ing.canonical_name if ing else None,
                        emoji=ing.emoji if ing else None,
                        category=ing.category if ing else None,
                        is_staple=bool(ing and ing.is_staple),
                    ),
                    "quantity": lot.quantity,
                    "unit": lot.unit,
                    "presence_state": lot.presence_state,
                    "location": lot.location,
                    "purchased_on": lot.purchased_on,
                    "label_date": lot.label_date,
                    "label_date_type": lot.label_date_type,
                    "opened_on": lot.opened_on,
                    "version": lot.version,
                    "created_at": lot.created_at,
                    "updated_at": lot.updated_at,
                    "use_soon_hint": use_soon_hint(
                        presence_state=lot.presence_state,
                        label_date=lot.label_date,
                        created_at=lot.created_at,
                        use_soon_days=ing.use_soon_days if ing else None,
                        today=today,
                    ),
                }
            )
        )
    return out


async def lot_out(session: AsyncSession, household_id: uuid.UUID, lot_id: uuid.UUID) -> LotOut:
    found = await lots_out(session, household_id, [lot_id])
    if not found:
        raise ApiError(404, "not_found", "Pantry item not found")
    return found[0]


def touch(lot: PantryLot) -> None:
    lot.version += 1
    lot.updated_at = utcnow()


def _pick_existing(candidates: list[PantryLot], unit: str) -> PantryLot | None:
    """The lot a repeated tap refers to: a non-empty lot, preferring the same unit, oldest first."""
    live = [lot for lot in candidates if lot.presence_state != "empty"]
    if not live:
        return None
    live.sort(key=lambda lot: (lot.unit != unit, lot.created_at, lot.id))
    return live[0]


async def add_items(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    actor_id: uuid.UUID,
    items: Sequence[AddItem],
    operation_key: str,
    movement_kind: str = "add",
    reason: str = "add",
) -> tuple[AddResult, bool]:
    """Add stock lots: the one entry point for every module that adds to a household pantry.

    Used by `POST /v1/pantry/items`, accepted receipt lines and the shopping list's explicit
    "add to pantry" action (a purchase is never stock until a person confirms it, constitution I).
    The caller has already checked membership (FOR SHARE) and claimed an idempotency key.
    Returns the result and whether any lot was created.
    """
    hid = household_id
    ingredient_ids = sorted({item.ingredient_id for item in items})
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
    results: list[tuple[str, uuid.UUID]] = []
    changed = created = False
    for item in items:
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
                    actor_id=actor_id,
                    operation_key=operation_key,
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
            created_by=actor_id,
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
            kind=movement_kind,
            before=None,
            after=quantity,
            delta=quantity,
            actor_id=actor_id,
            operation_key=operation_key,
        )
        results.append(("created", lot.id))
        changed = created = True
    await session.flush()
    revision = (
        await bump_pantry_revision(session, hid, reason) if changed else await pantry_revision(session, hid)
    )
    by_id = {lot.id: lot for lot in await lots_out(session, hid, [lot_id for _, lot_id in results])}
    out = AddResult(
        pantry_revision=revision,
        items=[AddedItem.model_validate({"outcome": o, "lot": by_id[i]}) for o, i in results],
    )
    return out, created
