import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Unit = Literal["g", "ml", "pcs", "tbsp", "tsp", "cup"]
Location = Literal["fridge", "freezer", "pantry", "counter", "other"]
LabelDateType = Literal["best_before", "use_by", "packaged_on"]
PresenceState = Literal["present", "unknown_amount", "empty"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IngredientRef(BaseModel):
    id: uuid.UUID
    slug: str | None
    name: str | None
    emoji: str | None
    category: str | None
    is_staple: bool


class LotOut(BaseModel):
    id: uuid.UUID
    ingredient: IngredientRef
    quantity: Decimal | None = Field(description="Decimal string; null means the amount is unknown")
    unit: str
    presence_state: PresenceState
    location: Location
    purchased_on: date | None
    label_date: date | None
    label_date_type: LabelDateType | None
    opened_on: date | None
    version: int
    created_at: datetime
    updated_at: datetime
    use_soon_hint: bool = Field(
        description="Priority heuristic only (label date within 3 days, or typical shelf life nearly"
        " reached). It is not a food-safety judgement (FR-03)."
    )


class PantryOut(BaseModel):
    pantry_revision: int
    lots: list[LotOut]


class AddItem(Strict):
    ingredient_id: uuid.UUID
    quantity: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=3)
    unit: Unit | None = None
    location: Location | None = None
    purchased_on: date | None = None
    label_date: date | None = None
    label_date_type: LabelDateType | None = None
    opened_on: date | None = None
    new_lot: bool = Field(
        default=False,
        description="True records a separate purchase (e.g. a second bag of spinach with its own date)."
        " False never creates a duplicate lot for an ingredient already in the pantry.",
    )


class AddItems(Strict):
    items: list[AddItem] = Field(min_length=1, max_length=50)


class AddedItem(BaseModel):
    outcome: Literal["created", "existing", "amount_filled"]
    lot: LotOut


class AddResult(BaseModel):
    pantry_revision: int
    items: list[AddedItem]


class LotPatch(Strict):
    """Omitted fields are unchanged; `quantity: null` marks the amount as unknown."""

    expected_version: int = Field(ge=1)
    quantity: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=3)
    unit: Unit | None = None
    location: Location | None = None
    purchased_on: date | None = None
    label_date: date | None = None
    label_date_type: LabelDateType | None = None
    opened_on: date | None = None
