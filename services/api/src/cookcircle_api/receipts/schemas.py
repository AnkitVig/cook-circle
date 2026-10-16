import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cookcircle_api.pantry.schemas import Location, Unit

ImportStatus = Literal["processing", "ready_for_review", "needs_manual_entry", "completed"]
LineStatus = Literal["proposed", "accepted", "rejected", "edited"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IngredientBrief(BaseModel):
    id: uuid.UUID
    name: str


class ReceiptLineOut(BaseModel):
    id: uuid.UUID
    position: int
    raw_text: str
    proposed_ingredient: IngredientBrief | None = Field(description="A suggestion only; you confirm it")
    confidence: Decimal | None = Field(
        description="0 to 1 confidence in the proposed match; shown to the user"
    )
    ingredient: IngredientBrief | None = Field(description="What you confirmed (or edited)")
    quantity: Decimal | None = Field(description="Purchased amount; null = unknown")
    unit: str | None
    status: LineStatus
    pantry_lot_id: uuid.UUID | None = Field(description="Set once the accepted line was added to the pantry")


class ReceiptOut(BaseModel):
    id: uuid.UUID
    status: ImportStatus
    retailer: str | None
    purchased_on: date | None
    fallback_reason: str | None = Field(description="Why lines must be entered manually, if they must")
    image_available: bool = Field(description="False after the retention period (30 days) or deletion")
    created_at: datetime
    accepted_at: datetime | None
    lines: list[ReceiptLineOut]


class ReceiptSummary(BaseModel):
    id: uuid.UUID
    status: ImportStatus
    line_count: int
    created_at: datetime


class ReceiptPatch(Strict):
    retailer: str | None = Field(default=None, max_length=80)
    purchased_on: date | None = None


class LinePatch(Strict):
    """`accepted` confirms the proposal; changing ingredient, amount or unit makes it `edited`."""

    status: Literal["accepted", "rejected"] | None = None
    ingredient_id: uuid.UUID | None = None
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    unit: Unit | None = None


class LineCreate(Strict):
    ingredient_id: uuid.UUID
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    unit: Unit | None = None
    label: str | None = Field(default=None, max_length=200)


class AcceptRequest(Strict):
    location: Location | None = None


class AcceptOut(BaseModel):
    receipt: ReceiptOut
    pantry_revision: int
    added_lots: list[uuid.UUID]
