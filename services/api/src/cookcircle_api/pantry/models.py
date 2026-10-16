"""Household pantry lots and the append-only movement log (FR-03, §11)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class PantryLot(Base):
    __tablename__ = "pantry_lots"
    __table_args__ = (
        CheckConstraint("quantity is null or quantity >= 0", name="quantity"),
        CheckConstraint("presence_state in ('present','unknown_amount','empty')", name="presence"),
        CheckConstraint("location in ('fridge','freezer','pantry','counter','other')", name="location"),
        CheckConstraint(
            "label_date_type is null or label_date_type in ('best_before','use_by','packaged_on')",
            name="label_type",
        ),
        Index("pantry_by_household_ingredient", "household_id", "ingredient_id"),
        Index(
            "pantry_date_priority",
            "household_id",
            "label_date",
            postgresql_where=text("presence_state <> 'empty'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"), nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    presence_state: Mapped[str] = mapped_column(Text, nullable=False, default="unknown_amount")
    location: Mapped[str] = mapped_column(Text, nullable=False, default="pantry")
    purchased_on: Mapped[date | None] = mapped_column(Date)
    label_date: Mapped[date | None] = mapped_column(Date)
    label_date_type: Mapped[str | None] = mapped_column(Text)
    opened_on: Mapped[date | None] = mapped_column(Date)
    unit_cost_minor: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class InventoryMovement(Base):
    """Every stock change, including unknown-quantity state changes with a null delta."""

    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(
            "kind in ('add','edit','remove','cook','undo','waste','plan_reserve','import')", name="kind"
        ),
        UniqueConstraint("household_id", "operation_key", "pantry_lot_id", name="operation_line"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    pantry_lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pantry_lots.id", ondelete="SET NULL"))
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"), nullable=False)
    quantity_delta: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    before_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    after_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    cook_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    operation_key: Mapped[str] = mapped_column(Text, nullable=False)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()


__all__ = ["InventoryMovement", "PantryLot"]
