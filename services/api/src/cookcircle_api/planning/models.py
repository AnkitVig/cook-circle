"""Weekly meal plans, soft stock reservations, shopping lists and leftovers (C2-C, C2-D, §11).

Plans are proposed use, never consumption (Cycle 2 gate). Reservations are soft: they never
change a lot's physical quantity, and `available = quantity - active reservations` never goes
below zero because of a reservation.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk

UNITS = "('g','ml','pcs','tbsp','tsp','cup')"


class MealPlan(Base):
    __tablename__ = "meal_plans"
    __table_args__ = (UniqueConstraint("household_id", "week_start", name="household_week"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class MealPlanItem(Base):
    __tablename__ = "meal_plan_items"
    __table_args__ = (
        CheckConstraint("servings > 0", name="servings"),
        CheckConstraint("meal_slot in ('breakfast','lunch','dinner','snack')", name="slot"),
        CheckConstraint("status in ('planned','cooked','skipped')", name="status"),
        Index("meal_plan_items_by_plan", "meal_plan_id", "planned_on"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    meal_plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("meal_plans.id", ondelete="CASCADE"), nullable=False
    )
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    planned_on: Mapped[date] = mapped_column(Date, nullable=False)
    meal_slot: Mapped[str] = mapped_column(Text, nullable=False)
    recipe_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipe_versions.id"), nullable=False)
    servings: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="planned")
    cook_event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cook_events.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class InventoryReservation(Base):
    """A soft hold of known stock in one lot for one planned meal. Never a stock movement."""

    __tablename__ = "inventory_reservations"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("status in ('active','released')", name="status"),
        CheckConstraint(
            "release_reason is null or release_reason in ('cooked','skipped','changed','removed')",
            name="reason",
        ),
        Index("active_reservations_by_lot", "pantry_lot_id", postgresql_where=text("status = 'active'")),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    meal_plan_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("meal_plan_items.id", ondelete="CASCADE"), nullable=False
    )
    pantry_lot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pantry_lots.id", ondelete="CASCADE"), nullable=False
    )
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    release_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = timestamp_now()
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShoppingList(Base):
    __tablename__ = "shopping_lists"
    __table_args__ = (CheckConstraint("status in ('active','archived')", name="status"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    meal_plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meal_plans.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class ShoppingItem(Base):
    """`to_buy` has an amount when it is known; `check_pantry` never has one (D-016)."""

    __tablename__ = "shopping_items"
    __table_args__ = (
        CheckConstraint("kind in ('to_buy','check_pantry')", name="kind"),
        CheckConstraint("source in ('plan','manual')", name="source"),
        CheckConstraint("quantity is null or quantity > 0", name="quantity"),
        CheckConstraint(f"unit is null or unit in {UNITS}", name="unit"),
        CheckConstraint("kind <> 'check_pantry' or quantity is null", name="check_has_no_amount"),
        CheckConstraint("char_length(label) between 1 and 200", name="label"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    shopping_list_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shopping_lists.id", ondelete="CASCADE"), nullable=False
    )
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingredients.id"))
    label: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="to_buy")
    source: Mapped[str] = mapped_column(Text, nullable=False, default="manual")
    checked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    added_to_pantry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pantry_lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pantry_lots.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp_now()


class LeftoverBatch(Base):
    """Cooked portions kept for later. Separate from raw stock: never touches pantry lots."""

    __tablename__ = "leftover_batches"
    __table_args__ = (
        CheckConstraint("portions >= 0", name="portions"),
        CheckConstraint("location in ('fridge','freezer','counter','other')", name="location"),
        CheckConstraint("status in ('active','finished','discarded')", name="status"),
        Index("leftovers_by_household", "household_id", "status"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    cook_event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cook_events.id", ondelete="CASCADE"), nullable=False
    )
    portions: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    location: Mapped[str] = mapped_column(Text, nullable=False, default="fridge")
    stored_on: Mapped[date] = mapped_column(Date, nullable=False)
    use_by_hint: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


__all__ = [
    "InventoryReservation",
    "LeftoverBatch",
    "MealPlan",
    "MealPlanItem",
    "ShoppingItem",
    "ShoppingList",
]
