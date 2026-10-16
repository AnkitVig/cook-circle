import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Outcome = Literal["deducted", "insufficient", "verify_remaining", "not_in_pantry", "skipped"]


class CookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe_version_id: uuid.UUID | None = None
    recipe_id: uuid.UUID | None = Field(default=None, description="Uses the recipe's current version")
    servings: Decimal = Field(gt=0, le=100, max_digits=6, decimal_places=2)
    used: dict[uuid.UUID, Decimal] = Field(
        default_factory=dict,
        description="Amounts actually used, in the recipe's unit, keyed by ingredient id. 0 = not used.",
    )

    @model_validator(mode="after")
    def _one_recipe_reference(self) -> "CookRequest":
        if (self.recipe_version_id is None) == (self.recipe_id is None):
            raise ValueError("Provide exactly one of recipe_version_id or recipe_id")
        for amount in self.used.values():
            if amount < 0 or amount > Decimal("1000000"):
                raise ValueError("Used amounts must be between 0 and 1,000,000")
        return self


class CookConfirm(CookRequest):
    accept_shortfall: bool = Field(
        default=False, description="True sets short lots to 0 instead of returning 409 insufficient_stock"
    )
    impression_id: uuid.UUID | None = None
    meal_plan_item_id: uuid.UUID | None = Field(
        default=None,
        description="The planned meal this cook fulfils. After the cook commits, that meal is marked"
        " cooked and its soft reservations are released (C2-C).",
    )


class LotChange(BaseModel):
    lot_id: uuid.UUID
    before: Decimal | None
    after: Decimal | None
    taken: Decimal


class PlanLine(BaseModel):
    position: int
    ingredient_id: uuid.UUID
    ingredient_name: str | None
    needed: Decimal | None = Field(description="Recipe amount scaled to the servings; null = to taste")
    used: Decimal | None
    unit: str | None = Field(description="Null when the recipe lists this ingredient in several units")
    outcome: Outcome
    before: Decimal | None = Field(description="Known matching stock before cooking, if any")
    after: Decimal | None
    lots: list[LotChange]


class CookPlan(BaseModel):
    recipe_id: uuid.UUID
    recipe_version_id: uuid.UUID
    title: str
    servings: Decimal
    pantry_revision: int
    has_shortfall: bool
    lines: list[PlanLine]


class CookEventOut(BaseModel):
    cook_event_id: uuid.UUID
    status: Literal["confirmed", "undone"]
    recipe_id: uuid.UUID
    recipe_version_id: uuid.UUID
    title: str
    servings_made: Decimal
    portions_remaining: Decimal
    cooked_at: datetime
    pantry_revision: int
    lines: list[PlanLine]


class Restored(BaseModel):
    ingredient_id: uuid.UUID
    lot_id: uuid.UUID
    amount: Decimal | None = Field(description="Null when the lot's amount is now unknown and was left so")
    unit: str
    recreated: bool


class UndoOut(BaseModel):
    cook_event_id: uuid.UUID
    status: Literal["undone"]
    pantry_revision: int
    restored: list[Restored]
    dependent_intake_entries: int = Field(
        description="Diary entries (any member's) still referencing this batch. They are not changed;"
        " each person corrects their own diary."
    )


class CookHistoryItem(BaseModel):
    id: uuid.UUID
    recipe_id: uuid.UUID | None = Field(description="Null if the recipe is no longer visible (withdrawn)")
    recipe_version_id: uuid.UUID
    title: str
    emoji: str | None
    servings_made: Decimal
    portions_remaining: Decimal
    actor_id: uuid.UUID | None
    actor_display_name: str | None
    status: Literal["confirmed", "undone"]
    cooked_at: datetime
    undone_at: datetime | None
