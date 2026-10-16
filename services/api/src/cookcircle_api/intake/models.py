"""Private intake diary (FR-09). Never visible to other household members (constitution II)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class IntakeEntry(Base):
    __tablename__ = "intake_entries"
    __table_args__ = (
        CheckConstraint("entry_kind in ('cook_portion','catalog_food','manual')", name="kind"),
        CheckConstraint("status in ('active','deleted')", name="status"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint(
            "(entry_kind = 'cook_portion' and cook_event_id is not null)"
            " or (entry_kind = 'catalog_food' and food_source_id is not null)"
            " or (entry_kind = 'manual')",
            name="source",
        ),
        Index("intake_retry_guard", "user_id", "operation_key", unique=True),
        Index(
            "intake_by_user_day",
            "user_id",
            "local_date",
            "consumed_at",
            postgresql_where=text("status = 'active'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    entry_kind: Mapped[str] = mapped_column(Text, nullable=False)
    cook_event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cook_events.id", ondelete="SET NULL"))
    food_source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("food_sources.id"))
    label: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    meal_slot: Mapped[str | None] = mapped_column(Text)
    consumed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    time_zone: Mapped[str] = mapped_column(Text, nullable=False)
    nutrition_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    operation_key: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = timestamp_now()


class IntakeRevision(Base):
    __tablename__ = "intake_revisions"
    id: Mapped[uuid.UUID] = uuid_pk()
    intake_entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("intake_entries.id", ondelete="CASCADE"), nullable=False
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    previous: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    new: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = timestamp_now()


class SavedRecipe(Base):
    __tablename__ = "saved_recipes"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    saved_at: Mapped[datetime] = timestamp_now()
