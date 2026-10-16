import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MealSlot = Literal["breakfast", "lunch", "dinner", "snack"]
Nutrient = Annotated[Decimal, Field(ge=0, le=100000, max_digits=10, decimal_places=3)]
Portions = Annotated[Decimal, Field(gt=0, le=100, max_digits=6, decimal_places=3)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _When(Strict):
    consumed_at: datetime | None = Field(default=None, description="Defaults to now")
    local_date: date | None = Field(
        default=None, description="Explicit diary day; defaults to consumed_at in your profile's time zone"
    )
    meal_slot: MealSlot | None = None


class CookPortionIn(_When):
    kind: Literal["cook_portion"]
    cook_event_id: uuid.UUID
    portions: Portions


class ManualIn(_When):
    kind: Literal["manual"]
    label: str = Field(min_length=1, max_length=120)
    kcal: Nutrient | None = None
    protein_g: Nutrient | None = None
    carb_g: Nutrient | None = None
    fat_g: Nutrient | None = None


class CatalogFoodIn(_When):
    kind: Literal["catalog_food"]
    food_source_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    unit: str = Field(min_length=1, max_length=16)


IntakeIn = Annotated[CookPortionIn | ManualIn | CatalogFoodIn, Field(discriminator="kind")]


class IntakePatch(Strict):
    """Omitted fields are unchanged. Nutrient fields apply to manual entries only."""

    portions: Portions | None = None
    label: str | None = Field(default=None, min_length=1, max_length=120)
    kcal: Nutrient | None = None
    protein_g: Nutrient | None = None
    carb_g: Nutrient | None = None
    fat_g: Nutrient | None = None
    consumed_at: datetime | None = None
    local_date: date | None = None
    meal_slot: MealSlot | None = None
    reason: str | None = Field(default=None, max_length=200)


class IntakeOut(BaseModel):
    id: uuid.UUID
    kind: Literal["cook_portion", "catalog_food", "manual"]
    label: str
    quantity: Decimal
    unit: str
    meal_slot: str | None
    consumed_at: datetime
    local_date: date
    time_zone: str
    cook_event_id: uuid.UUID | None
    status: Literal["active", "deleted"]
    nutrition: dict[str, Any] = Field(description="Immutable snapshot; values are decimal strings or null")
    created_at: datetime


class NutrientTotal(BaseModel):
    total: Decimal | None = Field(description="Sum of known values; null when no entry has this nutrient")
    known_entries: int
    incomplete_entries: int = Field(description="Entries missing this nutrient, excluded from the total")


class DaySummary(BaseModel):
    date: date
    basis: Literal["logged_food"] = Field(
        default="logged_food", description="Totals cover only what was logged, not everything eaten"
    )
    entries: int
    is_partial: bool
    nutrients: dict[str, NutrientTotal]
