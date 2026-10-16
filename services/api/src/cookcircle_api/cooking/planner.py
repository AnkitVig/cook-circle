"""Deterministic cook deduction plan (FR-08, D-016). Pure: no I/O, Decimal only.

Ported from the device prototype (`apps/mobile/src/domain/kitchen.ts` planDeductions), extended
for several lots per ingredient:

- skipped: the cook says none was used (0).
- not_in_pantry: the household has no lot of the ingredient at all.
- verify_remaining: the amount is unknown ("to taste", mixed units) or the known stock in the
  recipe's unit does not cover it while other lots have an unknown amount or a different unit.
  Nothing is deducted and no conversion is ever guessed.
- deducted: known stock in the recipe's unit covers the amount; lots are drawn oldest label
  date first, then purchase date, then creation.
- insufficient: only known, same-unit stock exists (lots that ran out count as 0) and it is
  short. Deducting sets those lots to 0, and only when the cook accepts the shortfall.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

QUANT = Decimal("0.001")


@dataclass(frozen=True)
class LotView:
    id: uuid.UUID
    ingredient_id: uuid.UUID
    quantity: Decimal | None
    unit: str
    presence_state: str
    label_date: date | None
    purchased_on: date | None
    created_at: datetime


@dataclass(frozen=True)
class Need:
    position: int
    ingredient_id: uuid.UUID
    name: str | None
    needed: Decimal | None
    unit: str | None
    record_unit: str


@dataclass
class Take:
    lot_id: uuid.UUID
    before: Decimal | None
    after: Decimal | None
    taken: Decimal


@dataclass
class Line:
    position: int
    ingredient_id: uuid.UUID
    name: str | None
    needed: Decimal | None
    used: Decimal | None
    unit: str | None
    outcome: str
    before: Decimal | None
    after: Decimal | None
    lots: list[Take] = field(default_factory=list)


def q3(value: Decimal) -> Decimal:
    return value.quantize(QUANT)


def scale(amount: Decimal | None, recipe_servings: Decimal, servings: Decimal) -> Decimal | None:
    if amount is None:
        return None
    if recipe_servings <= 0 or servings <= 0:
        raise ValueError("Servings must be positive")
    return q3(amount * servings / recipe_servings)


def _draw_order(lot: LotView) -> tuple[bool, date, bool, date, datetime, uuid.UUID]:
    return (
        lot.label_date is None,
        lot.label_date or date.max,
        lot.purchased_on is None,
        lot.purchased_on or date.max,
        lot.created_at,
        lot.id,
    )


def plan_line(need: Need, lots: list[LotView], used: Decimal | None) -> Line:
    amount = q3(used) if used is not None else need.needed

    def line(
        outcome: str, before: Decimal | None, after: Decimal | None, takes: list[Take] | None = None
    ) -> Line:
        return Line(
            need.position,
            need.ingredient_id,
            need.name,
            need.needed,
            amount,
            need.unit,
            outcome,
            before,
            after,
            takes or [],
        )

    mine = [lot for lot in lots if lot.ingredient_id == need.ingredient_id]
    live = [lot for lot in mine if lot.presence_state != "empty"]
    matching = [lot for lot in live if lot.quantity is not None and lot.unit == need.unit]
    others = [lot for lot in live if lot not in matching]
    # Lots that ran out are known stock of 0, so a shortfall is reported rather than hidden.
    known = (
        sum((lot.quantity or Decimal(0) for lot in matching), Decimal(0))
        if matching or (mine and not live)
        else None
    )

    if amount is not None and amount == 0:
        return line("skipped", known, known)
    if not mine:
        return line("not_in_pantry", None, None)
    if amount is None or need.unit is None:
        return line("verify_remaining", known, known)
    if matching and known is not None and known >= amount:
        remaining = amount
        takes: list[Take] = []
        for lot in sorted(matching, key=_draw_order):
            if remaining == 0:
                break
            have = lot.quantity or Decimal(0)
            taken = min(have, remaining)
            remaining -= taken
            takes.append(Take(lot.id, have, q3(have - taken), q3(taken)))
        return line("deducted", known, q3(known - amount), takes)
    if others:
        # Some stock has an unknown amount or another unit: it may cover the rest. Never guess.
        return line("verify_remaining", known, known)
    assert known is not None
    shortfall = [
        Take(lot.id, lot.quantity, Decimal("0.000"), q3(lot.quantity or Decimal(0)))
        for lot in sorted(matching, key=_draw_order)
    ]
    return line("insufficient", known, Decimal("0.000"), shortfall)


def plan(needs: list[Need], lots: list[LotView], used: dict[uuid.UUID, Decimal]) -> list[Line]:
    return [plan_line(need, lots, used.get(need.ingredient_id)) for need in needs]
