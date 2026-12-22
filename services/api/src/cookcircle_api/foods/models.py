"""Isolated cache of third-party branded-food lookups (C2-A, Part 1d).

Open Food Facts data is ODbL share-alike. It lives only here, with its licence and attribution
on every row, and is never merged into `food_sources` / `food_nutrients` (T51).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Numeric, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class ExternalFoodCache(Base):
    __tablename__ = "external_food_cache"
    __table_args__ = (
        UniqueConstraint("gtin", "provider", name="gtin_provider"),
        CheckConstraint("provider in ('open_food_facts')", name="provider"),
        CheckConstraint("status in ('found','not_found')", name="status"),
        CheckConstraint("gtin ~ '^[0-9]{14}$'", name="gtin"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    gtin: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    licence: Mapped[str] = mapped_column(Text, nullable=False)
    attribution: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    product_name: Mapped[str | None] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(Text)
    serving_size: Mapped[str | None] = mapped_column(Text)
    serving_quantity: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    serving_unit: Mapped[str | None] = mapped_column(Text)
    # {nutrient_code: decimal string | null}; missing stays null, never 0.
    nutrients_per_100g: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    fetched_at: Mapped[datetime] = timestamp_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


__all__ = ["ExternalFoodCache"]
