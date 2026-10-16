"""Shopping lists from a week plan, manual items, tick-off, export and add-to-pantry (C2-C, D-081).

    to buy = scaled needs of planned meals - stock this plan already holds - unreserved known stock

Unknown amounts are never guessed (D-016): if more is needed and the household has the
ingredient with an unknown amount or in another unit, the line is "check pantry" with no amount.
Ticking an item is only a note. A purchase becomes stock only through the explicit
add-to-pantry action, which calls the pantry service (constitution I).
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.catalog.models import Ingredient
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.ops import utcnow
from cookcircle_api.cooking.service import RecipeContext
from cookcircle_api.pantry.models import PantryLot
from cookcircle_api.pantry.schemas import AddItem
from cookcircle_api.pantry.service import add_items, household_today, q3
from cookcircle_api.planning import pdf
from cookcircle_api.planning import schemas as s
from cookcircle_api.planning.models import (
    InventoryReservation,
    MealPlan,
    MealPlanItem,
    ShoppingItem,
    ShoppingList,
)
from cookcircle_api.planning.service import ZERO, active_reserved_by_lot, available, recipe_or_none


@dataclass
class Total:
    ingredient_id: uuid.UUID
    name: str | None
    amount: Decimal | None  # None = to taste or mixed units
    unit: str | None


def _merge(totals: dict[uuid.UUID, Total], recipe: RecipeContext, servings: Decimal) -> None:
    for need in recipe.needs(servings):
        current = totals.get(need.ingredient_id)
        if current is None:
            totals[need.ingredient_id] = Total(need.ingredient_id, need.name, need.needed, need.unit)
            continue
        if current.unit is None or need.unit is None or current.unit != need.unit:
            current.amount, current.unit = None, None
        elif current.amount is not None and need.needed is not None:
            current.amount = q3(current.amount + need.needed)
        else:
            current.amount = None


async def compute_lines(session: AsyncSession, plan: MealPlan) -> list[tuple[Total, str, Decimal | None]]:
    """(total need, kind, quantity) for every ingredient the week still needs. Read-only."""
    items = (
        (
            await session.execute(
                select(MealPlanItem).where(
                    MealPlanItem.meal_plan_id == plan.id, MealPlanItem.status == "planned"
                )
            )
        )
        .scalars()
        .all()
    )
    totals: dict[uuid.UUID, Total] = {}
    recipes: dict[uuid.UUID, RecipeContext | None] = {}
    for item in items:
        if item.recipe_version_id not in recipes:
            recipes[item.recipe_version_id] = await recipe_or_none(session, item.recipe_version_id)
        recipe = recipes[item.recipe_version_id]
        if recipe is not None:  # an unreadable recipe contributes nothing rather than failing the list
            _merge(totals, recipe, item.servings)
    if not totals:
        return []
    own_rows = (
        await session.execute(
            select(
                InventoryReservation.ingredient_id,
                InventoryReservation.unit,
                func.sum(InventoryReservation.quantity),
            )
            .where(
                InventoryReservation.meal_plan_item_id.in_([i.id for i in items]),
                InventoryReservation.status == "active",
            )
            .group_by(InventoryReservation.ingredient_id, InventoryReservation.unit)
        )
    ).all()
    own = {(ing, unit): Decimal(total) for ing, unit, total in own_rows}
    lots = list(
        (
            await session.execute(
                select(PantryLot).where(
                    PantryLot.household_id == plan.household_id,
                    PantryLot.ingredient_id.in_(list(totals)),
                    PantryLot.presence_state != "empty",
                )
            )
        )
        .scalars()
        .all()
    )
    reserved = await active_reserved_by_lot(session, [lot.id for lot in lots])
    out: list[tuple[Total, str, Decimal | None]] = []
    for total in sorted(totals.values(), key=lambda t: (t.name or "", t.ingredient_id)):
        mine = [lot for lot in lots if lot.ingredient_id == total.ingredient_id]
        if total.amount is None or total.unit is None:
            # To taste / mixed units: never invent an amount.
            out.append((total, "check_pantry" if mine else "to_buy", None))
            continue
        matching = [lot for lot in mine if lot.quantity is not None and lot.unit == total.unit]
        uncertain = [lot for lot in mine if lot not in matching]
        free = sum((available(lot, reserved.get(lot.id, ZERO)) or ZERO for lot in matching), ZERO)
        to_buy = q3(total.amount - own.get((total.ingredient_id, total.unit), ZERO) - free)
        if to_buy <= 0:
            continue
        if uncertain:
            out.append((total, "check_pantry", None))
        else:
            out.append((total, "to_buy", to_buy))
    return out


async def lock_list(session: AsyncSession, household_id: uuid.UUID, list_id: uuid.UUID) -> ShoppingList:
    found = (
        await session.execute(
            select(ShoppingList)
            .where(ShoppingList.id == list_id, ShoppingList.household_id == household_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if found is None:
        raise not_found("Shopping list")
    return found


def _touch(lst: ShoppingList) -> None:
    lst.version += 1
    lst.updated_at = utcnow()


async def generate(
    session: AsyncSession, *, household_id: uuid.UUID, actor_id: uuid.UUID, plan: MealPlan
) -> s.ShoppingListOut:
    """Create or refresh the week's list. Manual and ticked items are kept; the rest is recomputed."""
    # Serialize regenerations of one week's list on the plan row.
    await session.execute(text("select 1 from app.meal_plans where id = :p for update"), {"p": plan.id})
    lines = await compute_lines(session, plan)
    lst = (
        await session.execute(
            select(ShoppingList)
            .where(
                ShoppingList.household_id == household_id,
                ShoppingList.meal_plan_id == plan.id,
                ShoppingList.status == "active",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if lst is None:
        lst = ShoppingList(
            id=uuid.uuid4(),
            household_id=household_id,
            meal_plan_id=plan.id,
            title=f"Week of {plan.week_start.isoformat()}",
            status="active",
            version=1,
            created_by=actor_id,
        )
        session.add(lst)
        await session.flush()
    else:
        await session.execute(
            text(
                "delete from app.shopping_items where shopping_list_id = :l and source = 'plan'"
                " and not checked and added_to_pantry_at is null"
            ),
            {"l": lst.id},
        )
        _touch(lst)
    kept = (
        (await session.execute(select(ShoppingItem).where(ShoppingItem.shopping_list_id == lst.id)))
        .scalars()
        .all()
    )
    done = {i.ingredient_id for i in kept if i.source == "plan" and i.ingredient_id is not None}
    position = max((i.position for i in kept), default=-1) + 1
    for total, kind, quantity in lines:
        if total.ingredient_id in done:
            continue  # already ticked or added this week
        session.add(
            ShoppingItem(
                id=uuid.uuid4(),
                shopping_list_id=lst.id,
                household_id=household_id,
                position=position,
                ingredient_id=total.ingredient_id,
                label=total.name or "Ingredient",
                quantity=quantity,
                unit=total.unit if kind == "to_buy" and quantity is not None else None,
                kind=kind,
                source="plan",
                checked=False,
            )
        )
        position += 1
    await session.flush()
    return await list_out(session, lst)


async def create_list(
    session: AsyncSession, *, household_id: uuid.UUID, actor_id: uuid.UUID, title: str
) -> s.ShoppingListOut:
    lst = ShoppingList(
        id=uuid.uuid4(),
        household_id=household_id,
        title=title,
        status="active",
        version=1,
        created_by=actor_id,
    )
    session.add(lst)
    await session.flush()
    return await list_out(session, lst)


async def add_manual_item(
    session: AsyncSession, *, household_id: uuid.UUID, list_id: uuid.UUID, body: s.ShoppingItemCreate
) -> s.ShoppingItemOut:
    lst = await lock_list(session, household_id, list_id)
    label = body.label
    if body.ingredient_id is not None:
        ing = await session.get(Ingredient, body.ingredient_id)
        if ing is None:
            raise ApiError(422, "unknown_ingredient", "That ingredient is not in the catalog")
        label = label or ing.canonical_name
    position = (
        await session.execute(
            select(func.coalesce(func.max(ShoppingItem.position), -1)).where(
                ShoppingItem.shopping_list_id == lst.id
            )
        )
    ).scalar_one()
    item = ShoppingItem(
        id=uuid.uuid4(),
        shopping_list_id=lst.id,
        household_id=household_id,
        position=int(position) + 1,
        ingredient_id=body.ingredient_id,
        label=label or "Item",
        quantity=q3(body.quantity) if body.quantity is not None else None,
        unit=body.unit,
        kind="to_buy",
        source="manual",
        checked=False,
    )
    session.add(item)
    _touch(lst)
    await session.flush()
    return item_out(item)


async def _locked_item(
    session: AsyncSession, household_id: uuid.UUID, list_id: uuid.UUID, item_id: uuid.UUID
) -> tuple[ShoppingList, ShoppingItem]:
    lst = await lock_list(session, household_id, list_id)
    item = (
        await session.execute(
            select(ShoppingItem)
            .where(ShoppingItem.id == item_id, ShoppingItem.shopping_list_id == lst.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if item is None:
        raise not_found("Shopping item")
    return lst, item


async def update_item(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    actor_id: uuid.UUID,
    list_id: uuid.UUID,
    item_id: uuid.UUID,
    body: s.ShoppingItemPatch,
) -> s.ShoppingItemOut:
    """Tick, untick or edit. Never touches stock: buying is not having (constitution I)."""
    lst, item = await _locked_item(session, household_id, list_id, item_id)
    fields = body.model_fields_set
    if "checked" in fields and body.checked is not None and body.checked != item.checked:
        item.checked = body.checked
        item.checked_at = utcnow() if body.checked else None
        item.checked_by = actor_id if body.checked else None
    if "label" in fields and body.label is not None:
        item.label = body.label
    if "quantity" in fields or "unit" in fields:
        if item.kind == "check_pantry" and body.quantity is not None:
            item.kind = "to_buy"
        if "quantity" in fields:
            item.quantity = q3(body.quantity) if body.quantity is not None else None
        if "unit" in fields:
            item.unit = body.unit
    _touch(lst)
    await session.flush()
    return item_out(item)


async def delete_item(
    session: AsyncSession, *, household_id: uuid.UUID, list_id: uuid.UUID, item_id: uuid.UUID
) -> None:
    lst, item = await _locked_item(session, household_id, list_id, item_id)
    await session.delete(item)
    _touch(lst)
    await session.flush()


async def add_to_pantry(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    actor_id: uuid.UUID,
    list_id: uuid.UUID,
    body: s.AddToPantry,
    operation_key: str,
) -> s.AddToPantryOut:
    """The explicit "I bought this, put it in the pantry" action. Each line becomes a new lot."""
    lst = await lock_list(session, household_id, list_id)
    ids = [line.item_id for line in body.items]
    if len(set(ids)) != len(ids):
        raise ApiError(422, "duplicate_item", "Each shopping item can be added once per request")
    items = {
        i.id: i
        for i in (
            await session.execute(
                select(ShoppingItem)
                .where(ShoppingItem.shopping_list_id == lst.id, ShoppingItem.id.in_(ids))
                .order_by(ShoppingItem.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    missing = [str(i) for i in ids if i not in items]
    if missing:
        raise ApiError(404, "not_found", "Shopping item not found", extra={"ids": missing})
    free_text = [str(i) for i in ids if items[i].ingredient_id is None]
    if free_text:
        raise ApiError(
            422,
            "needs_ingredient",
            "Choose a pantry ingredient for these items first",
            extra={"ids": free_text},
        )
    already = [str(i) for i in ids if items[i].added_to_pantry_at is not None]
    if already:
        raise ApiError(
            409, "already_added", "Some items were already added to the pantry", extra={"ids": already}
        )
    today = await household_today(session, household_id)
    adds = []
    for line in body.items:
        item = items[line.item_id]
        assert item.ingredient_id is not None
        quantity = line.quantity if "quantity" in line.model_fields_set else item.quantity
        unit = line.unit or (item.unit if quantity is not None else None)
        adds.append(
            AddItem(
                ingredient_id=item.ingredient_id,
                quantity=quantity,
                unit=unit,  # type: ignore[arg-type]
                location=line.location,
                purchased_on=today,
                new_lot=True,
            )
        )
    result, _ = await add_items(
        session,
        household_id=household_id,
        actor_id=actor_id,
        items=adds,
        operation_key=operation_key,
        reason="shopping",
    )
    now = utcnow()
    for line, added in zip(body.items, result.items, strict=True):
        item = items[line.item_id]
        item.added_to_pantry_at = now
        item.pantry_lot_id = added.lot.id
        if not item.checked:
            item.checked, item.checked_at, item.checked_by = True, now, actor_id
    _touch(lst)
    await session.flush()
    return s.AddToPantryOut(pantry_revision=result.pantry_revision, items=[item_out(items[i]) for i in ids])


def item_out(item: ShoppingItem) -> s.ShoppingItemOut:
    return s.ShoppingItemOut.model_validate(item, from_attributes=True)


async def list_out(session: AsyncSession, lst: ShoppingList) -> s.ShoppingListOut:
    items = (
        (
            await session.execute(
                select(ShoppingItem)
                .where(ShoppingItem.shopping_list_id == lst.id)
                .order_by(ShoppingItem.position, ShoppingItem.created_at)
            )
        )
        .scalars()
        .all()
    )
    week_start = None
    if lst.meal_plan_id is not None:
        plan = await session.get(MealPlan, lst.meal_plan_id)
        week_start = plan.week_start if plan else None
    return s.ShoppingListOut(
        id=lst.id,
        title=lst.title,
        meal_plan_id=lst.meal_plan_id,
        week_start=week_start,
        status=lst.status,  # type: ignore[arg-type]
        version=lst.version,
        created_at=lst.created_at,
        updated_at=lst.updated_at,
        items=[item_out(i) for i in items],
    )


async def get_list(session: AsyncSession, household_id: uuid.UUID, list_id: uuid.UUID) -> s.ShoppingListOut:
    lst = (
        await session.execute(
            select(ShoppingList).where(ShoppingList.id == list_id, ShoppingList.household_id == household_id)
        )
    ).scalar_one_or_none()
    if lst is None:
        raise not_found("Shopping list")
    return await list_out(session, lst)


async def summaries(session: AsyncSession, household_id: uuid.UUID) -> list[s.ShoppingListSummary]:
    rows = (
        await session.execute(
            text(
                "select l.id, l.title, l.meal_plan_id, l.status, l.updated_at,"
                " count(i.id) as item_count, count(i.id) filter (where i.checked) as checked_count"
                " from app.shopping_lists l left join app.shopping_items i on i.shopping_list_id = l.id"
                " where l.household_id = :h group by l.id order by l.updated_at desc limit 50"
            ),
            {"h": household_id},
        )
    ).all()
    return [
        s.ShoppingListSummary(
            id=r.id,
            title=r.title,
            meal_plan_id=r.meal_plan_id,
            status=r.status,
            item_count=r.item_count,
            checked_count=r.checked_count,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def _amount(value: Decimal) -> str:
    text_value = format(value.normalize(), "f")
    return text_value


def line_text(item: s.ShoppingItemOut) -> str:
    box = "[x]" if item.checked else "[ ]"
    if item.kind == "check_pantry":
        detail = " (check pantry)"
    elif item.quantity is not None:
        detail = f" ({_amount(item.quantity)} {item.unit})" if item.unit else f" ({_amount(item.quantity)})"
    else:
        detail = ""
    return f"{box} {item.label}{detail}"


def export_text(lst: s.ShoppingListOut) -> str:
    """Plain text for the share sheet and copy. No household or personal data beyond the list."""
    lines = [lst.title, ""]
    lines.extend(line_text(item) for item in lst.items)
    if not lst.items:
        lines.append("(empty list)")
    return "\n".join(lines) + "\n"


def export_pdf(lst: s.ShoppingListOut) -> bytes:
    return pdf.render(lst.title, [line_text(item) for item in lst.items])
