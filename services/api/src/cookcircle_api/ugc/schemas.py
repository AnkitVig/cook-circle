"""User recipe request and response models (E13). Amounts and nutrients travel as strings."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cookcircle_api.social.schemas import AuthorOut as AuthorOut

Unit = Literal["g", "ml", "pcs", "tbsp", "tsp", "cup"]
LineStatus = Literal["auto", "needs_confirmation", "confirmed", "unmapped"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RecipeIn(Strict):
    title: str = Field(min_length=1, max_length=120)
    summary: str | None = Field(default=None, max_length=500)
    cuisine: str = Field(default="other", min_length=1, max_length=40)
    meal_types: list[str] = Field(default_factory=list, max_length=6)
    steps: list[str] = Field(default_factory=list, max_length=50)
    yield_servings: int = Field(ge=1, le=24)
    time_minutes: int = Field(ge=1, le=1440)
    ingredient_lines: list[str] = Field(default_factory=list, max_length=60)
    hero_media_id: uuid.UUID | None = None


class ParseIn(Strict):
    lines: list[str] = Field(min_length=1, max_length=60)


class IngredientRef(BaseModel):
    id: uuid.UUID
    name: str


class ParsedLineOut(BaseModel):
    original_text: str
    ingredient: IngredientRef | None
    amount: str | None
    unit: str | None
    preparation_note: str | None
    confidence: str
    status: LineStatus
    needs_confirmation: bool


class LineOut(ParsedLineOut):
    id: uuid.UUID
    position: int


class ConfirmLineIn(Strict):
    ingredient_id: uuid.UUID
    amount: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=3)
    unit: Unit | None = None


class NutritionOut(BaseModel):
    """Macros appear only when every line is mapped and the estimate is complete (T32)."""

    status: Literal["complete", "incomplete"]
    label: str
    energy_kcal: str | None = None
    protein_g: str | None = None
    carb_g: str | None = None
    fat_g: str | None = None


class AttributionOut(BaseModel):
    removed: bool
    label: str
    recipe_id: uuid.UUID | None = None
    title: str | None = None
    author: AuthorOut | None = None


class ChecksOut(BaseModel):
    status: Literal["none", "pending", "passed", "failed", "in_review"]
    requested_tier: int | None
    failed: list[str]


class RecipeOut(BaseModel):
    id: uuid.UUID
    title: str
    summary: str | None
    cuisine: str
    meal_types: list[str]
    steps: list[str]
    yield_servings: int
    time_minutes: int
    trust_tier: int
    visibility_label: str
    status: str
    is_mine: bool
    author: AuthorOut | None
    hero_media_id: uuid.UUID | None
    ingredient_lines: list[LineOut]
    nutrition: NutritionOut
    remixed_from: AttributionOut | None
    checks: ChecksOut | None
    moderation_state: Literal["held_for_review"] | None = None
    created_at: datetime


class RecipeSummaryOut(BaseModel):
    id: uuid.UUID
    title: str
    trust_tier: int
    status: str
    nutrition_status: str


class TierIn(Strict):
    tier: Literal[0, 1, 2, 3]
