"""Receipt imports and their proposed lines (C2-B, §11 later-cycle extensions, §13).

An import is private to the uploader (image, raw text, lines). Nothing here is stock: only lines
the uploader accepts are added to the household pantry, through the pantry service
(constitution I: a purchase is not stock).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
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
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk

UNITS = "('g','ml','pcs','tbsp','tsp','cup')"


class ReceiptImport(Base):
    __tablename__ = "receipt_imports"
    __table_args__ = (
        # Duplicate guard: the same image cannot be imported twice into one household.
        UniqueConstraint("household_id", "image_sha256", name="household_image"),
        CheckConstraint(
            "status in ('processing','ready_for_review','needs_manual_entry','completed')", name="status"
        ),
        CheckConstraint("content_type in ('image/jpeg','image/png','image/heic','image/webp')", name="type"),
        CheckConstraint("byte_size > 0 and byte_size <= 10485760", name="size"),
        Index("receipt_imports_by_user", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="processing")
    image_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    image_key: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    retailer: Mapped[str | None] = mapped_column(Text)
    purchased_on: Mapped[date | None] = mapped_column(Date)
    extractor: Mapped[str | None] = mapped_column(Text)
    fallback_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    image_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReceiptLine(Base):
    """A proposed line. `proposed_*` come from extraction/mapping; `ingredient_id`/`quantity`/
    `unit` are what the user confirmed (equal to the proposal when accepted unedited)."""

    __tablename__ = "receipt_lines"
    __table_args__ = (
        CheckConstraint("status in ('proposed','accepted','rejected','edited')", name="status"),
        CheckConstraint("confidence is null or (confidence >= 0 and confidence <= 1)", name="confidence"),
        CheckConstraint("quantity is null or quantity > 0", name="quantity"),
        CheckConstraint(f"unit is null or unit in {UNITS}", name="unit"),
        CheckConstraint("char_length(raw_text) <= 500", name="raw_text"),
        Index("receipt_lines_by_import", "receipt_import_id", "position"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    receipt_import_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("receipt_imports.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_ingredient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingredients.id"))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingredients.id"))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="proposed")
    pantry_lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pantry_lots.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


__all__ = ["ReceiptImport", "ReceiptLine"]
