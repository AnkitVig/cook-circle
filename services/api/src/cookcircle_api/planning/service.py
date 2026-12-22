"""Weekly meal plans and soft stock reservations (C2-C, Cycle 2 gate).

A plan is proposed use, never consumption. A reservation holds known stock of one lot for one
planned meal; it never changes a lot's physical quantity and never makes available stock
negative:

    available(lot) = max(0, quantity - active reservations)

Lock order for every reservation write: membership row (FOR SHARE) → meal plan item row
(FOR UPDATE) → pantry lots by id (FOR UPDATE). Cooking takes membership → lots → household and
never locks plan rows; the `cook.confirmed` handler locks only the plan item and its
reservations, so the orders never cross. Nothing here calls the network.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.ops import utcnow
from cookcircle_api.cooking.service import RecipeContext, load_recipe
from cookcircle_api.pantry.models import PantryLot
from cookcircle_api.pantry.service import lock_lots_for_ingredients, pantry_revision, q3
from cookcircle_api.planning import schemas as s
from cookcircle_api.planning.models import InventoryReservation, MealPlan, MealPlanItem

ZERO = Decimal("0.000")


def week_end(week_start: date) -> date:
    return week_start + timedelta(days=6)


def _draw_order(lot: PantryLot) -> tuple[bool, date, bool, date, datetime, uuid.UUID]:
    """Same order cooking draws in (D-111): oldest label date, then purchase, then creation."""
    return (
        lot.label_date is None,
        lot.label_date or date.max,
        lot.purchased_on is None,
        lot.purchased_on or date.max,
        lot.created_at,
        lot.id,
    )


async def active_reserved_by_lot(
    session: AsyncSession, lot_ids: list[uuid.UUID], *, exclude_item: uuid.UUID | None = None
) -> dict[uuid.UUID, Decimal]:
    if not lot_ids:
        return {}
    stmt = (
        select(InventoryReservation.pantry_lot_id, func.sum(InventoryReservation.quantity))
        .where(
            InventoryReservation.pantry_lot_id.in_(lot_ids),
            InventoryReservation.status == "active",
        )
        .group_by(InventoryReservation.pantry_lot_id)
    )
    if exclude_item is not None:
        stmt = stmt.where(InventoryReservation.meal_plan_item_id != exclude_item)
    return {lot_id: Decimal(total) for lot_id, total in (await session.execute(stmt)).all()}


def available(lot: PantryLot, reserved: Decimal) -> Decimal | None:
    if lot.quantity is None:
        return None
    return max(ZERO, q3(lot.quantity - reserved))


@dataclass
class Draft:
    """A computed reservation line before it is written."""

    ingredient_id: uuid.UUID
    name: str | None
    needed: Decimal | None
    unit: str | None
    outcome: str
    takes: list[tuple[uuid.UUID, Decimal]] = field(default_factory=list)

    @property
    def reserved(self) -> Decimal:
        return q3(sum((q for _, q in self.takes), ZERO))

    def out(self) -> s.ReservationLine:
        return s.ReservationLine.model_validate(
            {
                "ingredient_id": self.ingredient_id,
                "ingredient_name": self.name,
                "needed": self.needed,
                "reserved": self.reserved,
                "unit": self.unit,
                "outcome": self.outcome,
                "lots": [{"lot_id": lot_id, "quantity": q} for lot_id, q in self.takes],
            }
        )


def plan_reservations(
    recipe: RecipeContext, servings: Decimal, lots: list[PantryLot], reserved: dict[uuid.UUID, Decimal]
) -> list[Draft]:
    """Pure: which known stock this meal would hold. Unknown amounts are never guessed (D-016)."""
    drafts: list[Draft] = []
    for need in recipe.needs(servings):
        mine = [lot for lot in lots if lot.ingredient_id == need.ingredient_id]
        live = [lot for lot in mine if lot.presence_state != "empty"]
        if need.needed is None or need.unit is None:
            outcome = "check_pantry" if live else "not_in_pantry"
            drafts.append(Draft(need.ingredient_id, need.name, need.needed, need.unit, outcome))
            continue
        if need.needed == 0:
            drafts.append(Draft(need.ingredient_id, need.name, need.needed, need.unit, "reserved"))
            continue
        matching = sorted(
            (lot for lot in live if lot.quantity is not None and lot.unit == need.unit), key=_draw_order
        )
        if not matching:
            # Only unknown amounts or other units (or nothing): nothing to hold.
            outcome = "check_pantry" if live else "not_in_pantry"
            drafts.append(Draft(need.ingredient_id, need.name, need.needed, need.unit, outcome))
            continue
        remaining = need.needed
        takes: list[tuple[uuid.UUID, Decimal]] = []
        for lot in matching:
            if remaining <= 0:
                break
            free = available(lot, reserved.get(lot.id, ZERO)) or ZERO
            take = min(free, remaining)
            if take > 0:
                takes.append((lot.id, q3(take)))
                remaining -= take
        outcome = "reserved" if remaining <= 0 else "short"
        drafts.append(Draft(need.ingredient_id, need.name, need.needed, need.unit, outcome, takes))
    return drafts


async def recipe_or_none(session: AsyncSession, version_id: uuid.UUID) -> RecipeContext | None:
    """A planned recipe that the caller can no longer see (withdrawn, or someone's private draft
    after they left) must not break the whole week's plan or shopping list."""
    try:
        return await load_recipe(session, recipe_version_id=version_id, recipe_id=None)
    except ApiError as exc:
        if exc.status == 404:
            return None
        raise


async def require_household_visible(
    session: AsyncSession, household_id: uuid.UUID, recipe_id: uuid.UUID
) -> None:
    """Plans are shared: only published recipes or this household's own recipes can be planned."""
    ok = (
        await session.execute(
            text("select status = 'published' or household_id = :h from app.recipes where id = :r"),
            {"h": household_id, "r": recipe_id},
        )
    ).scalar_one_or_none()
    if not ok:
        raise ApiError(
            422,
            "recipe_not_shared",
            "Only published or household recipes can go in the shared plan",
            "Share the recipe with your household first.",
        )


async def get_plan(session: AsyncSession, household_id: uuid.UUID, week_start: date) -> MealPlan | None:
    return (
        await session.execute(
            select(MealPlan).where(MealPlan.household_id == household_id, MealPlan.week_start == week_start)
        )
    ).scalar_one_or_none()


async def ensure_plan(
    session: AsyncSession, household_id: uuid.UUID, week_start: date, actor_id: uuid.UUID
) -> tuple[MealPlan, bool]:
    """Create the week's plan if it doesn't exist. Concurrent creates converge on one row."""
    inserted = (
        await session.execute(
            text(
                "insert into app.meal_plans (household_id, week_start, created_by) values (:h, :w, :u)"
                " on conflict (household_id, week_start) do nothing returning id"
            ),
            {"h": household_id, "w": week_start, "u": actor_id},
        )
    ).first()
    plan = await get_plan(session, household_id, week_start)
    assert plan is not None
    return plan, inserted is not None


async def lock_item(session: AsyncSession, household_id: uuid.UUID, item_id: uuid.UUID) -> MealPlanItem:
    item = (
        await session.execute(
            select(MealPlanItem)
            .where(MealPlanItem.id == item_id, MealPlanItem.household_id == household_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if item is None:
        raise not_found("Planned meal")
    return item


async def release(session: AsyncSession, item_id: uuid.UUID, reason: str) -> None:
    await session.execute(
        text(
            "update app.inventory_reservations set status = 'released', release_reason = :r,"
            " released_at = now() where meal_plan_item_id = :i and status = 'active'"
        ),
        {"i": item_id, "r": reason},
    )


async def reserve(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    item: MealPlanItem,
    recipe: RecipeContext,
    accept_partial: bool,
) -> list[Draft]:
    """Write this item's reservations. The caller holds the item lock and has released its old ones."""
    needs = recipe.needs(item.servings)
    lots = await lock_lots_for_ingredients(session, household_id, [n.ingredient_id for n in needs])
    reserved = await active_reserved_by_lot(session, [lot.id for lot in lots], exclude_item=item.id)
    drafts = plan_reservations(recipe, item.servings, lots, reserved)
    short = [d for d in drafts if d.outcome == "short"]
    if short and not accept_partial:
        raise ApiError(
            409,
            "over_reservation",
            "Not enough unreserved stock for this meal",
            "Other planned meals may already hold it. Confirm to reserve what is left;"
            " the rest goes on the shopping list.",
            extra={"lines": [d.out().model_dump(mode="json") for d in drafts]},
        )
    by_id = {lot.id: lot for lot in lots}
    for draft in drafts:
        for lot_id, quantity in draft.takes:
            lot = by_id[lot_id]
            session.add(
                InventoryReservation(
                    id=uuid.uuid4(),
                    household_id=household_id,
                    meal_plan_item_id=item.id,
                    pantry_lot_id=lot_id,
                    ingredient_id=draft.ingredient_id,
                    quantity=quantity,
                    unit=lot.unit,
                    status="active",
                )
            )
    await session.flush()
    return drafts


def check_in_week(plan: MealPlan, planned_on: date) -> None:
    if not plan.week_start <= planned_on <= week_end(plan.week_start):
        raise ApiError(
            422,
            "outside_week",
            "That day is not in this week",
            extra={
                "week_start": plan.week_start.isoformat(),
                "week_end": week_end(plan.week_start).isoformat(),
            },
        )


async def add_item(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    actor_id: uuid.UUID,
    week_start: date,
    body: s.PlanItemCreate,
) -> s.PlanItemOut:
    recipe = await load_recipe(session, recipe_version_id=body.recipe_version_id, recipe_id=body.recipe_id)
    await require_household_visible(session, household_id, recipe.recipe_id)
    plan, _ = await ensure_plan(session, household_id, week_start, actor_id)
    check_in_week(plan, body.planned_on)
    item = MealPlanItem(
        id=uuid.uuid4(),
        meal_plan_id=plan.id,
        household_id=household_id,
        planned_on=body.planned_on,
        meal_slot=body.meal_slot,
        recipe_version_id=recipe.version_id,
        servings=body.servings,
        status="planned",
        version=1,
        created_by=actor_id,
    )
    session.add(item)
    await session.flush()
    # A brand-new row: lock it so the order stays membership → item → lots.
    item = await lock_item(session, household_id, item.id)
    drafts = await reserve(
        session, household_id=household_id, item=item, recipe=recipe, accept_partial=body.accept_partial
    )
    return item_out(item, recipe, [d.out() for d in drafts])


async def update_item(
    session: AsyncSession, *, household_id: uuid.UUID, item_id: uuid.UUID, body: s.PlanItemPatch
) -> s.PlanItemOut:
    item = await lock_item(session, household_id, item_id)
    if item.version != body.expected_version:
        recipe = await load_recipe(session, recipe_version_id=item.recipe_version_id, recipe_id=None)
        current = await item_view(session, item, recipe)
        raise ApiError(
            409,
            "stale_version",
            "Someone else changed this meal",
            extra={"current": current.model_dump(mode="json")},
        )
    if item.status == "cooked":
        raise ApiError(409, "already_cooked", "This meal was already cooked")
    fields = body.model_fields_set - {"expected_version", "accept_partial"}
    recipe = await load_recipe(session, recipe_version_id=item.recipe_version_id, recipe_id=None)
    if "planned_on" in fields and body.planned_on is not None:
        plan = await session.get(MealPlan, item.meal_plan_id)
        assert plan is not None
        check_in_week(plan, body.planned_on)
        item.planned_on = body.planned_on
    if "meal_slot" in fields and body.meal_slot is not None:
        item.meal_slot = body.meal_slot
    servings_changed = "servings" in fields and body.servings is not None and body.servings != item.servings
    if servings_changed and body.servings is not None:
        item.servings = body.servings
    new_status = body.status if "status" in fields and body.status is not None else item.status
    if new_status == "skipped":
        await release(session, item.id, "skipped")
    elif new_status == "planned" and (servings_changed or item.status == "skipped"):
        await release(session, item.id, "changed")
        await session.flush()
        await reserve(
            session, household_id=household_id, item=item, recipe=recipe, accept_partial=body.accept_partial
        )
    item.status = new_status
    item.version += 1
    item.updated_at = utcnow()
    await session.flush()
    return await item_view(session, item, recipe)


async def delete_item(session: AsyncSession, *, household_id: uuid.UUID, item_id: uuid.UUID) -> None:
    item = await lock_item(session, household_id, item_id)
    await release(session, item.id, "removed")
    await session.flush()
    await session.delete(item)
    await session.flush()


def item_out(item: MealPlanItem, recipe: RecipeContext, lines: list[s.ReservationLine]) -> s.PlanItemOut:
    return s.PlanItemOut(
        id=item.id,
        planned_on=item.planned_on,
        meal_slot=item.meal_slot,  # type: ignore[arg-type]
        recipe_id=recipe.recipe_id,
        recipe_version_id=recipe.version_id,
        title=recipe.title,
        emoji=recipe.emoji,
        servings=item.servings,
        status=item.status,  # type: ignore[arg-type]
        cook_event_id=item.cook_event_id,
        version=item.version,
        reservations=lines if item.status == "planned" else [],
    )


async def item_view(session: AsyncSession, item: MealPlanItem, recipe: RecipeContext) -> s.PlanItemOut:
    """Current reservation lines for an item, read back from the database."""
    if item.status != "planned":
        return item_out(item, recipe, [])
    rows = (
        await session.execute(
            select(InventoryReservation).where(
                InventoryReservation.meal_plan_item_id == item.id, InventoryReservation.status == "active"
            )
        )
    ).scalars()
    held: dict[uuid.UUID, list[tuple[uuid.UUID, Decimal]]] = {}
    for r in rows:
        held.setdefault(r.ingredient_id, []).append((r.pantry_lot_id, r.quantity))
    needs = recipe.needs(item.servings)
    ingredient_ids = [n.ingredient_id for n in needs]
    present = set(
        (
            await session.execute(
                select(PantryLot.ingredient_id).where(
                    PantryLot.household_id == item.household_id,
                    PantryLot.ingredient_id.in_(ingredient_ids),
                    PantryLot.presence_state != "empty",
                )
            )
        )
        .scalars()
        .all()
    )
    lines = []
    for need in needs:
        takes = sorted(held.get(need.ingredient_id, []))
        total = q3(sum((q for _, q in takes), ZERO))
        if need.needed is None or need.unit is None:
            outcome = "check_pantry" if need.ingredient_id in present else "not_in_pantry"
        elif total >= need.needed:
            outcome = "reserved"
        elif need.ingredient_id not in present:
            outcome = "not_in_pantry"
        else:
            outcome = "short"
        lines.append(Draft(need.ingredient_id, need.name, need.needed, need.unit, outcome, takes).out())
    return item_out(item, recipe, lines)


async def plan_out(session: AsyncSession, plan: MealPlan) -> s.MealPlanOut:
    items = (
        (
            await session.execute(
                select(MealPlanItem)
                .where(MealPlanItem.meal_plan_id == plan.id)
                .order_by(MealPlanItem.planned_on, MealPlanItem.meal_slot, MealPlanItem.created_at)
            )
        )
        .scalars()
        .all()
    )
    recipes: dict[uuid.UUID, RecipeContext | None] = {}
    out = []
    for item in items:
        if item.recipe_version_id not in recipes:
            recipes[item.recipe_version_id] = await recipe_or_none(session, item.recipe_version_id)
        recipe = recipes[item.recipe_version_id]
        if recipe is None:
            out.append(
                s.PlanItemOut(
                    id=item.id,
                    planned_on=item.planned_on,
                    meal_slot=item.meal_slot,  # type: ignore[arg-type]
                    recipe_id=None,
                    recipe_version_id=item.recipe_version_id,
                    title="Recipe no longer available",
                    emoji=None,
                    servings=item.servings,
                    status=item.status,  # type: ignore[arg-type]
                    cook_event_id=item.cook_event_id,
                    version=item.version,
                    reservations=[],
                )
            )
            continue
        out.append(await item_view(session, item, recipe))
    return s.MealPlanOut(
        id=plan.id,
        week_start=plan.week_start,
        week_end=week_end(plan.week_start),
        version=plan.version,
        items=out,
    )


async def availability(session: AsyncSession, household_id: uuid.UUID) -> s.AvailabilityOut:
    lots = list(
        (
            await session.execute(
                select(PantryLot).where(PantryLot.household_id == household_id).order_by(PantryLot.id)
            )
        )
        .scalars()
        .all()
    )
    reserved = await active_reserved_by_lot(session, [lot.id for lot in lots])
    out = []
    for lot in lots:
        held = q3(reserved.get(lot.id, ZERO))
        out.append(
            s.LotAvailability(
                lot_id=lot.id,
                ingredient_id=lot.ingredient_id,
                quantity=lot.quantity,
                unit=lot.unit,
                reserved=held,
                available=available(lot, held),
                over_reserved=lot.quantity is not None and held > lot.quantity,
            )
        )
    return s.AvailabilityOut(pantry_revision=await pantry_revision(session, household_id), lots=out)


async def mark_cooked(session: AsyncSession, payload: dict[str, Any]) -> None:
    """`cook.confirmed` handler (worker): release the planned meal's holds and mark it cooked.

    Idempotent: a replayed event finds the item already cooked and changes nothing.
    """
    item_id = payload.get("meal_plan_item_id")
    if not item_id:
        return
    row = (
        await session.execute(
            text("select id, status from app.meal_plan_items where id = :i and household_id = :h for update"),
            {"i": item_id, "h": payload.get("household_id")},
        )
    ).first()
    if row is None or row.status != "planned":
        return
    await release(session, row.id, "cooked")
    await session.execute(
        text(
            "update app.meal_plan_items set status = 'cooked', cook_event_id = :c,"
            " version = version + 1, updated_at = now() where id = :i"
        ),
        {"i": row.id, "c": payload.get("cook_event_id")},
    )


async def reopen_after_undo(session: AsyncSession, payload: dict[str, Any]) -> None:
    """`cook.undone` handler (worker): a planned meal whose cook was undone is planned again.

    Reservations are re-taken best effort (accept_partial): stock that's no longer free shows up
    on the shopping list instead of failing. Idempotent: an item already reopened is left alone.
    """
    cook_id = payload.get("cook_event_id")
    household = payload.get("household_id")
    if not cook_id or not household:
        return
    item = (
        await session.execute(
            select(MealPlanItem)
            .where(
                MealPlanItem.cook_event_id == uuid.UUID(cook_id),
                MealPlanItem.household_id == uuid.UUID(household),
                MealPlanItem.status == "cooked",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if item is None:
        return
    item.status = "planned"
    item.cook_event_id = None
    item.version += 1
    await session.flush()
    recipe = await recipe_or_none(session, item.recipe_version_id)
    if recipe is not None:
        await reserve(session, household_id=item.household_id, item=item, recipe=recipe, accept_partial=True)
