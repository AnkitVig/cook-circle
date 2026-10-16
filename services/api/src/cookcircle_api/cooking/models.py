"""Household cook batches and the ingredients actually used (FR-08)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class CookEvent(Base):
    __tablename__ = "cook_events"
    __table_args__ = (
        CheckConstraint("servings_made > 0", name="servings"),
        CheckConstraint("status in ('confirmed','undone')", name="status"),
        Index("cook_retry_guard", "household_id", "operation_key", unique=True),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("profiles.id", ondelete="SET NULL"))
    recipe_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipe_versions.id"), nullable=False)
    cooked_at: Mapped[datetime] = timestamp_now()
    servings_made: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    portions_remaining: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    batch_weight_g: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    nutrition_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="confirmed")
    operation_key: Mapped[str] = mapped_column(Text, nullable=False)
    impression_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CookIngredientUsage(Base):
    __tablename__ = "cook_ingredient_usage"
    __table_args__ = (
        CheckConstraint("actual_amount >= 0", name="amount"),
        CheckConstraint(
            "outcome in ('deducted','insufficient','verify_remaining','not_in_pantry','skipped')",
            name="outcome",
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    cook_event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cook_events.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"), nullable=False)
    pantry_lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pantry_lots.id", ondelete="SET NULL"))
    actual_amount: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    before_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    after_quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
