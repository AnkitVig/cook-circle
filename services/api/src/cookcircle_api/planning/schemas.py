import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cookcircle_api.pantry.schemas import Location as PantryLocation
from cookcircle_api.pantry.schemas import Unit

MealSlot = Literal["breakfast", "lunch", "dinner", "snack"]
ItemStatus = Literal["planned", "cooked", "skipped"]
ReservationOutcome = Literal["reserved", "short", "not_in_pantry", "check_pantry"]
ShoppingKind = Literal["to_buy", "check_pantry"]
LeftoverLocation = Literal["fridge", "freezer", "counter", "other"]
LeftoverStatus = Literal["active", "finished", "discarded"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- meal plans and reservations


class PlanItemCreate(Strict):
    planned_on: date
    meal_slot: MealSlot
    recipe_version_id: uuid.UUID | None = None
    recipe_id: uuid.UUID | None = Field(default=None, description="Uses the recipe's current version")
    servings: Decimal = Field(gt=0, le=100, max_digits=6, decimal_places=2)
    accept_partial: bool = Field(
        default=False,
        description="True reserves whatever unreserved stock there is instead of returning 409"
        " over_reservation when known stock is short. The rest goes on the shopping list.",
    )

    @model_validator(mode="after")
    def _one_recipe_reference(self) -> "PlanItemCreate":
        if (self.recipe_version_id is None) == (self.recipe_id is None):
            raise ValueError("Provide exactly one of recipe_version_id or recipe_id")
        return self


class PlanItemPatch(Strict):
    """Omitted fields are unchanged. `cooked` is set only by confirming a cook."""

    expected_version: int = Field(ge=1)
    planned_on: date | None = None
    meal_slot: MealSlot | None = None
    servings: Decimal | None = Field(default=None, gt=0, le=100, max_digits=6, decimal_places=2)
    status: Literal["planned", "skipped"] | None = None
    accept_partial: bool = False


class ReservedLot(BaseModel):
    lot_id: uuid.UUID
    quantity: Decimal


class ReservationLine(BaseModel):
    ingredient_id: uuid.UUID
    ingredient_name: str | None
    needed: Decimal | None = Field(description="Scaled recipe amount; null = to taste or mixed units")
    reserved: Decimal = Field(description="Soft hold on known stock; physical stock is unchanged")
    unit: str | None
    outcome: ReservationOutcome
    lots: list[ReservedLot]


class PlanItemOut(BaseModel):
    id: uuid.UUID
    planned_on: date
    meal_slot: MealSlot
    recipe_id: uuid.UUID | None = Field(description="Null if the recipe is no longer visible to you")
    recipe_version_id: uuid.UUID
    title: str
    emoji: str | None
    servings: Decimal
    status: ItemStatus
    cook_event_id: uuid.UUID | None
    version: int
    reservations: list[ReservationLine] = Field(
        description="Only for planned items; a cooked or skipped item holds nothing"
    )


class MealPlanOut(BaseModel):
    id: uuid.UUID
    week_start: date
    week_end: date
    version: int
    items: list[PlanItemOut]


class LotAvailability(BaseModel):
    lot_id: uuid.UUID
    ingredient_id: uuid.UUID
    quantity: Decimal | None = Field(description="Physical stock; null = amount unknown")
    unit: str
    reserved: Decimal
    available: Decimal | None = Field(
        description="quantity - active reservations, never below 0; null when the amount is unknown"
    )
    over_reserved: bool = Field(
        description="True when stock was used after planning and now covers less than is reserved"
    )


class AvailabilityOut(BaseModel):
    pantry_revision: int
    lots: list[LotAvailability]


# ---------------------------------------------------------------- shopping lists


class ShoppingItemOut(BaseModel):
    id: uuid.UUID
    position: int
    ingredient_id: uuid.UUID | None
    label: str
    quantity: Decimal | None = Field(description="Null for check_pantry lines or when unknown")
    unit: str | None
    kind: ShoppingKind
    source: Literal["plan", "manual"]
    checked: bool
    checked_at: datetime | None
    added_to_pantry_at: datetime | None = Field(
        description="Set only by the explicit add-to-pantry action; ticking never adds stock"
    )
    pantry_lot_id: uuid.UUID | None


class ShoppingListOut(BaseModel):
    id: uuid.UUID
    title: str
    meal_plan_id: uuid.UUID | None
    week_start: date | None
    status: Literal["active", "archived"]
    version: int
    created_at: datetime
    updated_at: datetime
    items: list[ShoppingItemOut]


class ShoppingListSummary(BaseModel):
    id: uuid.UUID
    title: str
    meal_plan_id: uuid.UUID | None
    status: Literal["active", "archived"]
    item_count: int
    checked_count: int
    updated_at: datetime


class ShoppingListCreate(Strict):
    title: str = Field(min_length=1, max_length=120)


class ShoppingItemCreate(Strict):
    label: str | None = Field(default=None, min_length=1, max_length=200)
    ingredient_id: uuid.UUID | None = None
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    unit: Unit | None = None

    @model_validator(mode="after")
    def _label_or_ingredient(self) -> "ShoppingItemCreate":
        if self.label is None and self.ingredient_id is None:
            raise ValueError("Provide a label or an ingredient_id")
        return self


class ShoppingItemPatch(Strict):
    checked: bool | None = None
    label: str | None = Field(default=None, min_length=1, max_length=200)
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    unit: Unit | None = None


class AddToPantryLine(Strict):
    item_id: uuid.UUID
    quantity: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=3,
        description="What was actually bought; defaults to the list amount (null = unknown)",
    )
    unit: Unit | None = None
    location: PantryLocation | None = None


class AddToPantry(Strict):
    items: list[AddToPantryLine] = Field(min_length=1, max_length=50)


class AddToPantryOut(BaseModel):
    pantry_revision: int
    items: list[ShoppingItemOut]


# ---------------------------------------------------------------- leftovers


class LeftoverCreate(Strict):
    cook_event_id: uuid.UUID
    portions: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=6,
        decimal_places=2,
        description="Defaults to every portion of the batch not already stored as leftovers",
    )
    location: LeftoverLocation = "fridge"
    stored_on: date | None = None
    use_by_hint: date | None = Field(
        default=None, description="The household's own reminder date. Not a food-safety date."
    )


class LeftoverPatch(Strict):
    expected_version: int = Field(ge=1)
    portions: Decimal | None = Field(default=None, ge=0, max_digits=6, decimal_places=2)
    location: LeftoverLocation | None = None
    use_by_hint: date | None = None


class LeftoverOut(BaseModel):
    id: uuid.UUID
    cook_event_id: uuid.UUID
    recipe_id: uuid.UUID | None
    title: str
    emoji: str | None
    portions: Decimal
    location: LeftoverLocation
    stored_on: date
    use_by_hint: date | None = Field(description="A reminder the household set; not a safety judgement")
    status: LeftoverStatus
    version: int
    created_at: datetime
    updated_at: datetime
