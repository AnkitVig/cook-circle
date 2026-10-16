"""Parsed ingredient lines and tier-check state for user recipes (gap 10; migration 0011).

User recipes reuse `recipes` / `recipe_versions` / `recipe_ingredients` (owner_type 'user').
A line that is mapped (confidence >= 0.8, or confirmed by the author) also has a
`recipe_ingredients` row, so the nutrition engine and the recommender read it like any other.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class UgcRecipeLine(Base):
    __tablename__ = "ugc_recipe_lines"
    __table_args__ = (
        CheckConstraint("status in ('auto','needs_confirmation','confirmed','unmapped')", name="status"),
        CheckConstraint("confidence between 0 and 1", name="confidence"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    recipe_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipe_versions.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingredients.id"))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    unit: Mapped[str | None] = mapped_column(Text)
    preparation_note: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal(0))
    status: Mapped[str] = mapped_column(Text, nullable=False)


class UgcRecipeState(Base):
    __tablename__ = "ugc_recipe_state"
    __table_args__ = (
        CheckConstraint("check_status in ('none','pending','passed','failed','in_review')", name="check"),
        CheckConstraint("nutrition_status in ('complete','incomplete')", name="nutrition"),
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    requested_tier: Mapped[int | None] = mapped_column(SmallInteger)
    check_status: Mapped[str] = mapped_column(Text, nullable=False, default="none")
    check_results: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    near_duplicate_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    nutrition_status: Mapped[str] = mapped_column(Text, nullable=False, default="incomplete")
    updated_at: Mapped[datetime] = timestamp_now()


__all__ = ["UgcRecipeLine", "UgcRecipeState"]
