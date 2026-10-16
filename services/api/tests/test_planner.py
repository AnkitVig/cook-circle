"""Pure cook-plan properties (FR-08, D-016, T02, T06): no negative stock, exact Decimal, no guessing."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from cookcircle_api.cooking.planner import LotView, Need, plan_line, scale

ING = uuid.uuid4()
NOW = datetime(2026, 10, 15, tzinfo=UTC)
amounts = st.decimals(min_value=Decimal("0.001"), max_value=Decimal("5000"), places=3)


def lot(quantity: Decimal | None, unit: str = "g", presence: str | None = None) -> LotView:
    state = presence or ("unknown_amount" if quantity is None else ("empty" if quantity == 0 else "present"))
    return LotView(uuid.uuid4(), ING, quantity, unit, state, None, None, NOW)


def need(amount: Decimal | None, unit: str | None = "g") -> Need:
    return Need(0, ING, "Spinach", amount, unit, unit or "g")


@given(st.lists(amounts, min_size=1, max_size=4), amounts)
def test_known_stock_never_goes_negative_and_takes_exactly(stock: list[Decimal], used: Decimal) -> None:
    lots = [lot(q) for q in stock]
    line = plan_line(need(used), lots, None)
    total = sum(stock, Decimal(0))
    assert line.outcome == ("deducted" if total >= used else "insufficient")
    assert all(t.after is not None and t.after >= 0 for t in line.lots)
    taken = sum((t.taken for t in line.lots), Decimal(0))
    assert taken == (used if total >= used else total)


@given(amounts, amounts)
def test_unknown_or_mismatched_units_are_never_deducted(known: Decimal, used: Decimal) -> None:
    assert plan_line(need(used), [lot(None)], None).outcome == "verify_remaining"
    assert plan_line(need(used), [lot(known, unit="cup")], None).outcome == "verify_remaining"
    assert plan_line(need(None), [lot(known)], None).outcome == "verify_remaining"
    assert plan_line(need(used, unit=None), [lot(known)], None).outcome == "verify_remaining"


def test_skipped_and_not_in_pantry() -> None:
    assert plan_line(need(Decimal(5)), [lot(Decimal(10))], Decimal(0)).outcome == "skipped"
    assert plan_line(need(Decimal(5)), [], None).outcome == "not_in_pantry"
    emptied = plan_line(need(Decimal(5)), [lot(Decimal(0))], None)
    assert emptied.outcome == "insufficient" and emptied.lots == []


def test_scaling_is_exact_decimal() -> None:
    assert scale(Decimal("200"), Decimal(2), Decimal("3")) == Decimal("300.000")
    assert scale(Decimal("100"), Decimal(3), Decimal(1)) == Decimal("33.333")
    assert scale(None, Decimal(2), Decimal(1)) is None
