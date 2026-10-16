"""Catalog request/response models. Quantities and nutrients travel as decimal strings."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Unit = Literal["g", "ml", "pcs", "tbsp", "tsp", "cup"]
Cuisine = Literal["indian", "american", "canadian"]
MealType = Literal["breakfast", "lunch", "dinner", "snack"]
Category = Literal["produce", "dairy_eggs", "protein", "grains", "pulses", "spices", "pantry", "staples"]
AllergenStatus = Literal["contains", "may_contain", "free", "unknown"]
ReviewStatus = Literal["draft", "reviewed", "retired"]
MappingStatus = Literal["proposed", "reviewed", "superseded", "rejected"]
AllergenCode = Literal[
    "peanut", "tree_nut", "milk", "egg", "wheat", "soy", "fish", "shellfish", "sesame", "mustard", "sulphites"
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- nutrition


class NutrientValue(BaseModel):
    value: str = Field(description="Unrounded decimal string; use for arithmetic")
    display: str = Field(description="Rounded by the shared server rule; show this")


class NutritionSource(BaseModel):
    provider: str
    version: str


class Nutrition(BaseModel):
    """Part 1d snapshot. A null nutrient is unknown and must display as "—", never 0."""

    basis: str
    servings: int | None = None
    portions: str | None = None
    amount: str | None = None
    unit: str | None = None
    grams: str | None = None
    status: Literal["complete", "partial", "unknown"]
    nutrients: dict[str, NutrientValue | None]
    missing: list[str]
    assumptions: list[str]
    sources: list[NutritionSource]


# ---------------------------------------------------------------- ingredients


class AllergenLink(BaseModel):
    code: str
    status: AllergenStatus


class IngredientOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    emoji: str | None
    category: str
    food_state: str
    default_unit: str
    is_staple: bool
    cuisines: list[str]
    diet_tags: list[str]
    use_soon_days: int | None
    review_status: str
    aliases: list[str]
    allergens: list[AllergenLink]
    matched_alias: str | None = None


class ConversionOut(BaseModel):
    unit: str
    food_state: str
    grams: str
    edible_fraction: str
    source: str


class MappedFood(BaseModel):
    food_id: uuid.UUID
    description: str
    provider: str
    data_version: str
    confidence: str


class IngredientDetail(IngredientOut):
    conversions: list[ConversionOut]
    nutrition_food: MappedFood | None


# ---------------------------------------------------------------- recipes


class RecipeIngredientOut(BaseModel):
    ingredient_id: uuid.UUID
    slug: str
    name: str
    emoji: str | None
    amount: str | None = Field(description="Scaled to the requested servings; null = unknown amount")
    unit: str
    optional: bool
    preparation_note: str | None


class RecipeSource(BaseModel):
    owner: str
    attribution: str | None
    license_type: str
    source_url: str | None


class RecipeSummary(BaseModel):
    id: uuid.UUID
    slug: str
    status: str
    version_id: uuid.UUID
    version_number: int
    title: str
    emoji: str | None
    cuisine: str
    meal_types: list[str]
    categories: list[str]
    time_minutes: int
    yield_servings: int
    spice: int
    review_state: str
    review_label: str = Field(description='"reviewed" or "draft, not yet reviewed"')
    nutrition: Nutrition | None = Field(description="Per serving; null when never computed")


class RecipeDetail(RecipeSummary):
    summary: str | None
    steps: list[str]
    equipment: list[str]
    servings: str = Field(description="Requested servings the ingredient amounts are scaled to")
    scale: str
    ingredients: list[RecipeIngredientOut]
    nutrition_for_servings: Nutrition | None
    source: RecipeSource | None
    nutrition_attribution: str | None


# ---------------------------------------------------------------- foods


class FoodOut(BaseModel):
    id: uuid.UUID
    description: str
    description_fr: str | None
    provider: str
    data_version: str
    food_state: str
    source_label: str
    ingredient_id: uuid.UUID | None = None
    ingredient_name: str | None = None


class FoodAmountOut(BaseModel):
    food: FoodOut
    nutrition: Nutrition


# ---------------------------------------------------------------- staff writes


class IngredientIn(Strict):
    slug: str = Field(pattern=r"^[a-z0-9_]{2,60}$")
    name: str = Field(min_length=1, max_length=120)
    category: Category
    default_unit: Unit
    food_state: str = Field(default="raw", pattern=r"^[a-z_]{2,30}$")
    emoji: str | None = Field(default=None, max_length=16)
    is_staple: bool = False
    cuisines: list[Cuisine] = []
    diet_tags: list[str] = []
    use_soon_days: int | None = Field(default=None, ge=1, le=3650)
    review_status: ReviewStatus = "draft"
    aliases: list[str] = []
    allergens: dict[AllergenCode, AllergenStatus] = {}


class IngredientPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: Category | None = None
    default_unit: Unit | None = None
    emoji: str | None = Field(default=None, max_length=16)
    is_staple: bool | None = None
    cuisines: list[Cuisine] | None = None
    diet_tags: list[str] | None = None
    use_soon_days: int | None = Field(default=None, ge=1, le=3650)
    review_status: ReviewStatus | None = None


class AliasIn(Strict):
    alias: str = Field(min_length=1, max_length=80)
    locale: str = Field(default="en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")


class AliasOut(BaseModel):
    id: uuid.UUID
    alias: str
    locale: str


class AllergenIn(Strict):
    status: AllergenStatus


class ConversionIn(Strict):
    grams: Decimal = Field(gt=0, max_digits=12, decimal_places=4)
    edible_fraction: Decimal = Field(default=Decimal(1), gt=0, le=1, max_digits=4, decimal_places=3)
    food_state: str = "raw"
    source: str = Field(min_length=3, max_length=200)


class RecipeLineIn(Strict):
    ingredient_id: uuid.UUID
    amount: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=3)
    unit: Unit
    food_state: str = "raw"
    optional: bool = False
    preparation_note: str | None = Field(default=None, max_length=200)


class VersionIn(Strict):
    title: str = Field(min_length=1, max_length=120)
    summary: str | None = Field(default=None, max_length=500)
    emoji: str | None = Field(default=None, max_length=16)
    cuisine: Cuisine
    meal_types: list[MealType] = []
    categories: list[str] = []
    equipment: list[str] = []
    steps: list[str] = Field(min_length=1)
    yield_servings: int = Field(gt=0, le=100)
    time_minutes: int = Field(gt=0, le=1440)
    spice: int = Field(default=0, ge=0, le=2)
    rights_id: uuid.UUID | None = None
    nutrition_assumptions: list[str] = []
    ingredients: list[RecipeLineIn] = Field(min_length=1)


class RecipeCreate(Strict):
    slug: str = Field(pattern=r"^[a-z0-9_-]{2,80}$")
    version: VersionIn


class VersionReview(Strict):
    decision: Literal["reviewed", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class PublishIn(Strict):
    version_id: uuid.UUID
    allow_partial_nutrition: bool = Field(
        default=False, description="Publish with partial nutrition; the snapshot lists what is missing"
    )


class WithdrawIn(Strict):
    reason: str = Field(min_length=3, max_length=500)


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    title: str
    review_state: str
    published_at: datetime | None
    nutrition: Nutrition | None


class AdminRecipeOut(BaseModel):
    id: uuid.UUID
    slug: str
    status: str
    trust_tier: int
    current_version_id: uuid.UUID | None
    published_at: datetime | None
    withdrawn_at: datetime | None
    versions: list[VersionOut]


class PublishCheck(BaseModel):
    version_id: uuid.UUID
    ready: bool
    blockers: list[str]
    unmapped_ingredients: list[str]
    nutrition: Nutrition


class MappingIn(Strict):
    ingredient_id: uuid.UUID
    food_source_id: uuid.UUID
    food_state: str = "raw"
    confidence: Decimal = Field(default=Decimal("0.80"), ge=0, le=1, max_digits=3, decimal_places=2)


class MappingDecision(Strict):
    note: str | None = Field(default=None, max_length=500)


class RepointIn(Strict):
    food_source_id: uuid.UUID
    note: str = Field(min_length=3, max_length=500)


class MappingOut(BaseModel):
    id: uuid.UUID
    ingredient_id: uuid.UUID
    ingredient_name: str
    food_source_id: uuid.UUID
    food_description: str
    provider: str
    data_version: str
    food_state: str
    confidence: str
    method: str
    review_status: str
    review_note: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    supersedes_id: uuid.UUID | None
