"""Cook confirmation and undo (FR-08, constitution I and V, D-016).

The confirm transaction follows §11 "Cooking transaction": active membership (row lock) →
idempotency claim → lots `FOR UPDATE` in id order → plan recomputed under the lock → batch,
usage, movements and lot balances → household pantry revision → outbox. Nothing here makes a
network call, and nothing here writes anyone's intake: cooking is not eating.
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.catalog.models import Ingredient, Recipe, RecipeIngredient, RecipeVersion
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.ops import emit, utcnow
from cookcircle_api.cooking import schemas as s
from cookcircle_api.cooking.models import CookEvent, CookIngredientUsage
from cookcircle_api.cooking.planner import Line, LotView, Need, plan, scale
from cookcircle_api.pantry.models import InventoryMovement, PantryLot
from cookcircle_api.pantry.service import (
    bump_pantry_revision,
    lock_lots_by_id,
    lock_lots_for_ingredients,
    pantry_revision,
    presence_for,
    record_movement,
    touch,
)
from cookcircle_api.planning.links import require_open_plan_item


@dataclass(frozen=True)
class RecipeLine:
    position: int
    ingredient_id: uuid.UUID
    name: str | None
    amount: Decimal | None
    unit: str


@dataclass(frozen=True)
class RecipeContext:
    recipe_id: uuid.UUID
    version_id: uuid.UUID
    title: str
    emoji: str | None
    yield_servings: int
    snapshot: dict[str, Any] | None
    lines: list[RecipeLine]

    def needs(self, servings: Decimal) -> list[Need]:
        """One need per ingredient. Same-unit lines are summed; mixed units have no unit (verify)."""
        grouped: dict[uuid.UUID, list[RecipeLine]] = {}
        for line in self.lines:
            grouped.setdefault(line.ingredient_id, []).append(line)
        needs = []
        for ingredient_id, lines in grouped.items():
            first = lines[0]
            units = {line.unit for line in lines}
            unit = first.unit if len(units) == 1 else None
            amounts = [line.amount for line in lines]
            total = (
                sum((a for a in amounts if a is not None), Decimal(0))
                if unit is not None and all(a is not None for a in amounts)
                else None
            )
            needs.append(
                Need(
                    position=first.position,
                    ingredient_id=ingredient_id,
                    name=first.name,
                    needed=scale(total, Decimal(self.yield_servings), servings),
                    unit=unit,
                    record_unit=first.unit,
                )
            )
        return sorted(needs, key=lambda n: n.position)


async def load_recipe(
    session: AsyncSession, *, recipe_version_id: uuid.UUID | None, recipe_id: uuid.UUID | None
) -> RecipeContext:
    """RLS decides visibility (published catalog, own or household recipes)."""
    if recipe_version_id is None:
        recipe = await session.get(Recipe, recipe_id)
        if recipe is None:
            raise not_found("Recipe")
        if recipe.current_version_id is None:
            raise ApiError(422, "recipe_has_no_version", "This recipe has no version to cook yet")
        recipe_version_id = recipe.current_version_id
    version = await session.get(RecipeVersion, recipe_version_id)
    if version is None:
        raise not_found("Recipe")
    rows = (
        await session.execute(
            select(RecipeIngredient, Ingredient.canonical_name)
            .outerjoin(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(RecipeIngredient.recipe_version_id == version.id)
            .order_by(RecipeIngredient.position, RecipeIngredient.id)
        )
    ).all()
    return RecipeContext(
        recipe_id=version.recipe_id,
        version_id=version.id,
        title=version.title,
        emoji=version.emoji,
        yield_servings=version.yield_servings,
        snapshot=version.nutrition_snapshot,
        lines=[RecipeLine(ri.position, ri.ingredient_id, name, ri.amount, ri.unit) for ri, name in rows],
    )


def _views(lots: list[PantryLot]) -> list[LotView]:
    return [
        LotView(
            id=lot.id,
            ingredient_id=lot.ingredient_id,
            quantity=lot.quantity,
            unit=lot.unit,
            presence_state=lot.presence_state,
            label_date=lot.label_date,
            purchased_on=lot.purchased_on,
            created_at=lot.created_at,
        )
        for lot in lots
    ]


def _check_used(recipe: RecipeContext, used: dict[uuid.UUID, Decimal]) -> None:
    known = {line.ingredient_id for line in recipe.lines}
    unknown = sorted(str(i) for i in used if i not in known)
    if unknown:
        raise ApiError(
            422,
            "unknown_ingredient",
            "Some used ingredients are not part of this recipe",
            "Substitutions are not supported yet.",
            extra={"ids": unknown},
        )


def plan_out(recipe: RecipeContext, servings: Decimal, revision: int, lines: list[Line]) -> s.CookPlan:
    return s.CookPlan(
        recipe_id=recipe.recipe_id,
        recipe_version_id=recipe.version_id,
        title=recipe.title,
        servings=servings,
        pantry_revision=revision,
        has_shortfall=any(line.outcome == "insufficient" for line in lines),
        lines=[line_out(line) for line in lines],
    )


def line_out(line: Line) -> s.PlanLine:
    return s.PlanLine.model_validate(
        {
            "position": line.position,
            "ingredient_id": line.ingredient_id,
            "ingredient_name": line.name,
            "needed": line.needed,
            "used": line.used,
            "unit": line.unit,
            "outcome": line.outcome,
            "before": line.before,
            "after": line.after,
            "lots": [
                {"lot_id": t.lot_id, "before": t.before, "after": t.after, "taken": t.taken}
                for t in line.lots
            ],
        }
    )


async def preview(session: AsyncSession, household_id: uuid.UUID, body: s.CookRequest) -> s.CookPlan:
    """Read-only plan: no locks, no writes. Selecting or viewing a recipe never deducts (FR-08)."""
    recipe = await load_recipe(session, recipe_version_id=body.recipe_version_id, recipe_id=body.recipe_id)
    _check_used(recipe, body.used)
    needs = recipe.needs(body.servings)
    lots = (
        (
            await session.execute(
                select(PantryLot).where(
                    PantryLot.household_id == household_id,
                    PantryLot.ingredient_id.in_([n.ingredient_id for n in needs]),
                )
            )
        )
        .scalars()
        .all()
    )
    lines = plan(needs, _views(list(lots)), body.used)
    return plan_out(recipe, body.servings, await pantry_revision(session, household_id), lines)


async def confirm(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    actor_id: uuid.UUID,
    operation_key: str,
    body: s.CookConfirm,
) -> s.CookEventOut:
    recipe = await load_recipe(session, recipe_version_id=body.recipe_version_id, recipe_id=body.recipe_id)
    _check_used(recipe, body.used)
    if body.impression_id is not None:
        # RLS on impressions is own-only, so this also proves the impression is the caller's.
        own = (
            await session.execute(
                text("select 1 from app.recommendation_impressions where id = :i"), {"i": body.impression_id}
            )
        ).first()
        if own is None:
            raise ApiError(422, "unknown_impression", "That recommendation isn't one of yours")
    if body.meal_plan_item_id is not None:
        await require_open_plan_item(
            session, household_id=household_id, item_id=body.meal_plan_item_id, recipe_id=recipe.recipe_id
        )
    needs = recipe.needs(body.servings)
    lots = await lock_lots_for_ingredients(session, household_id, [n.ingredient_id for n in needs])
    lines = plan(needs, _views(lots), body.used)
    if any(line.outcome == "insufficient" for line in lines) and not body.accept_shortfall:
        current = plan_out(recipe, body.servings, await pantry_revision(session, household_id), lines)
        raise ApiError(
            409,
            "insufficient_stock",
            "Not enough in the pantry for some ingredients",
            "Review the amounts, or confirm to set the short items to 0.",
            extra={"plan": current.model_dump(mode="json")},
        )

    cook = CookEvent(
        id=uuid.uuid4(),
        household_id=household_id,
        actor_id=actor_id,
        recipe_version_id=recipe.version_id,
        cooked_at=utcnow(),
        servings_made=body.servings,
        portions_remaining=body.servings,
        # The version's per-serving snapshot, copied as-is: later catalog edits never rewrite it (T52).
        nutrition_snapshot=recipe.snapshot,
        status="confirmed",
        operation_key=operation_key,
        impression_id=body.impression_id,
    )
    session.add(cook)
    await session.flush()

    by_id = {lot.id: lot for lot in lots}
    first_candidate: dict[uuid.UUID, uuid.UUID] = {}
    for lot in lots:
        if lot.presence_state != "empty":
            first_candidate.setdefault(lot.ingredient_id, lot.id)
    record_unit = {n.ingredient_id: n.record_unit for n in needs}
    stock_changed = False
    for line in lines:
        unit = line.unit or record_unit[line.ingredient_id]
        if line.lots:
            for take in line.lots:
                lot = by_id[take.lot_id]
                lot.quantity = take.after
                lot.presence_state = presence_for(lot.quantity)
                touch(lot)
                await record_movement(
                    session,
                    household_id=household_id,
                    lot=lot,
                    ingredient_id=line.ingredient_id,
                    unit=unit,
                    kind="cook",
                    before=take.before,
                    after=take.after,
                    delta=-take.taken,
                    actor_id=actor_id,
                    operation_key=operation_key,
                    cook_event_id=cook.id,
                )
                session.add(
                    CookIngredientUsage(
                        cook_event_id=cook.id,
                        position=line.position,
                        ingredient_id=line.ingredient_id,
                        pantry_lot_id=lot.id,
                        actual_amount=take.taken,
                        unit=unit,
                        outcome=line.outcome,
                        before_quantity=take.before,
                        after_quantity=take.after,
                    )
                )
                stock_changed = True
        else:
            session.add(
                CookIngredientUsage(
                    cook_event_id=cook.id,
                    position=line.position,
                    ingredient_id=line.ingredient_id,
                    pantry_lot_id=(
                        first_candidate.get(line.ingredient_id)
                        if line.outcome == "verify_remaining"
                        else None
                    ),
                    actual_amount=line.used or Decimal(0),
                    unit=unit,
                    outcome=line.outcome,
                    before_quantity=line.before,
                    after_quantity=line.after,
                )
            )
    await session.flush()
    revision = (
        await bump_pantry_revision(session, household_id, "cook")
        if stock_changed
        else await pantry_revision(session, household_id)
    )
    # Identifiers only: nutrition values never travel in events (constitution II).
    event: dict[str, Any] = {
        "cook_event_id": str(cook.id),
        "recipe_id": str(recipe.recipe_id),
        "recipe_version_id": str(recipe.version_id),
        "household_id": str(household_id),
        "actor_id": str(actor_id),
        "impression_id": str(body.impression_id) if body.impression_id else None,
    }
    if body.meal_plan_item_id is not None:
        # The planning handler marks the meal cooked and releases its reservations (C2-C).
        event["meal_plan_item_id"] = str(body.meal_plan_item_id)
    await emit(session, "cook.confirmed", event, household_id=household_id)
    return s.CookEventOut(
        cook_event_id=cook.id,
        status="confirmed",
        recipe_id=recipe.recipe_id,
        recipe_version_id=recipe.version_id,
        title=recipe.title,
        servings_made=body.servings,
        portions_remaining=body.servings,
        cooked_at=cook.cooked_at,
        pantry_revision=revision,
        lines=[line_out(line) for line in lines],
    )


async def dependent_intake_count(session: AsyncSession, cook_event_id: uuid.UUID) -> int:
    """Count of active diary entries (any member) on this batch, without exposing them (D-113)."""
    value = (
        await session.execute(text("select app.cook_dependent_intake_count(:c)"), {"c": cook_event_id})
    ).scalar_one()
    return int(value)


async def undo(
    session: AsyncSession,
    *,
    household_id: uuid.UUID,
    actor_id: uuid.UUID,
    cook_event_id: uuid.UUID,
) -> s.UndoOut:
    """Compensating movements restore what the cook deducted; history is never erased (D-016)."""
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
    if cook.status == "undone":
        raise ApiError(409, "already_undone", "This cook was already undone")

    usages = (
        (
            await session.execute(
                select(CookIngredientUsage)
                .where(
                    CookIngredientUsage.cook_event_id == cook.id,
                    CookIngredientUsage.outcome.in_(("deducted", "insufficient")),
                )
                .order_by(CookIngredientUsage.position, CookIngredientUsage.id)
            )
        )
        .scalars()
        .all()
    )
    originals = (
        (
            await session.execute(
                select(InventoryMovement).where(
                    InventoryMovement.cook_event_id == cook.id, InventoryMovement.kind == "cook"
                )
            )
        )
        .scalars()
        .all()
    )
    original_by_lot = {m.pantry_lot_id: m.id for m in originals if m.pantry_lot_id is not None}
    lots = {
        lot.id: lot
        for lot in await lock_lots_by_id(
            session, household_id, [u.pantry_lot_id for u in usages if u.pantry_lot_id is not None]
        )
    }
    op_key = f"undo:{cook.id}"
    restored: list[s.Restored] = []
    for usage in usages:
        if usage.before_quantity is None or usage.after_quantity is None:
            continue
        amount = usage.before_quantity - usage.after_quantity
        if amount <= 0:
            continue
        lot = lots.get(usage.pantry_lot_id) if usage.pantry_lot_id else None
        if lot is None:
            # The lot was removed after cooking: put the stock back as a new lot.
            lot = PantryLot(
                id=uuid.uuid4(),
                household_id=household_id,
                ingredient_id=usage.ingredient_id,
                quantity=amount,
                unit=usage.unit,
                presence_state=presence_for(amount),
                location="pantry",
                version=1,
                created_by=actor_id,
            )
            session.add(lot)
            await session.flush()
            await record_movement(
                session,
                household_id=household_id,
                lot=lot,
                ingredient_id=usage.ingredient_id,
                unit=usage.unit,
                kind="undo",
                before=None,
                after=amount,
                delta=amount,
                actor_id=actor_id,
                operation_key=op_key,
                cook_event_id=cook.id,
            )
            restored.append(
                s.Restored(
                    ingredient_id=usage.ingredient_id,
                    lot_id=lot.id,
                    amount=amount,
                    unit=usage.unit,
                    recreated=True,
                )
            )
            continue
        before = lot.quantity
        if before is None or lot.unit != usage.unit:
            # The amount became unknown (or was re-measured in another unit) since cooking:
            # leave it unknown and log a state-only compensation.
            after: Decimal | None = before
            delta: Decimal | None = None
            reported: Decimal | None = None
        else:
            after = before + amount
            delta = amount
            reported = amount
            lot.quantity = after
            lot.presence_state = presence_for(after)
            touch(lot)
        await record_movement(
            session,
            household_id=household_id,
            lot=lot,
            ingredient_id=usage.ingredient_id,
            unit=usage.unit,
            kind="undo",
            before=before,
            after=after,
            delta=delta,
            actor_id=actor_id,
            operation_key=op_key,
            cook_event_id=cook.id,
            reverses_id=original_by_lot.get(lot.id),
        )
        restored.append(
            s.Restored(
                ingredient_id=usage.ingredient_id,
                lot_id=lot.id,
                amount=reported,
                unit=usage.unit,
                recreated=False,
            )
        )
    cook.status = "undone"
    cook.undone_at = utcnow()
    await session.flush()
    revision = (
        await bump_pantry_revision(session, household_id, "undo")
        if restored
        else await pantry_revision(session, household_id)
    )
    await emit(
        session,
        "cook.undone",
        {"cook_event_id": str(cook.id), "household_id": str(household_id), "actor_id": str(actor_id)},
        household_id=household_id,
    )
    return s.UndoOut(
        cook_event_id=cook.id,
        status="undone",
        pantry_revision=revision,
        restored=restored,
        dependent_intake_entries=await dependent_intake_count(session, cook.id),
    )


async def history(session: AsyncSession, household_id: uuid.UUID, limit: int) -> list[s.CookHistoryItem]:
    rows = (
        await session.execute(
            text(
                "select c.id, v.recipe_id, c.recipe_version_id, coalesce(v.title, 'Recipe') as title, v.emoji, c.servings_made,"
                " c.portions_remaining, c.actor_id, p.display_name, c.status, c.cooked_at, c.undone_at"
                " from app.cook_events c"
                " left join app.recipe_versions v on v.id = c.recipe_version_id"
                " left join app.profiles p on p.id = c.actor_id"
                " where c.household_id = :h order by c.cooked_at desc, c.id desc limit :n"
            ),
            {"h": household_id, "n": limit},
        )
    ).all()
    return [
        s.CookHistoryItem(
            id=r.id,
            recipe_id=r.recipe_id,
            recipe_version_id=r.recipe_version_id,
            title=r.title,
            emoji=r.emoji,
            servings_made=r.servings_made,
            portions_remaining=r.portions_remaining,
            actor_id=r.actor_id,
            actor_display_name=r.display_name,
            status=r.status,
            cooked_at=r.cooked_at,
            undone_at=r.undone_at,
        )
        for r in rows
    ]
