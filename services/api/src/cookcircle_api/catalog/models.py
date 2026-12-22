"""Food, nutrition-source and recipe catalog (§11, FR-07, FR-12, Part 1d)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk

UNITS = "('g','ml','pcs','tbsp','tsp','cup')"


class Allergen(Base):
    __tablename__ = "allergens"
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class Ingredient(Base):
    __tablename__ = "ingredients"
    __table_args__ = (
        CheckConstraint("review_status in ('draft','reviewed','retired')", name="review"),
        CheckConstraint(f"default_unit in {UNITS}", name="unit"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    canonical_name: Mapped[str] = mapped_column(Text, nullable=False)
    food_state: Mapped[str] = mapped_column(Text, nullable=False, default="raw")
    category: Mapped[str] = mapped_column(Text, nullable=False)
    emoji: Mapped[str | None] = mapped_column(Text)
    image_asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    default_unit: Mapped[str] = mapped_column(Text, nullable=False)
    is_staple: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cuisines: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    diet_tags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    use_soon_days: Mapped[int | None] = mapped_column(SmallInteger)
    review_status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = timestamp_now()


class IngredientAlias(Base):
    __tablename__ = "ingredient_aliases"
    __table_args__ = (UniqueConstraint("normalized_alias", "locale", name="alias_locale"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    ingredient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False
    )
    locale: Mapped[str] = mapped_column(Text, nullable=False, default="en")
    alias: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_alias: Mapped[str] = mapped_column(Text, nullable=False)


class IngredientAllergen(Base):
    """`unknown` is a real state: absence of a row never implies allergen-free (A11)."""

    __tablename__ = "ingredient_allergens"
    __table_args__ = (
        CheckConstraint("status in ('contains','may_contain','free','unknown')", name="status"),
    )
    ingredient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE"), primary_key=True
    )
    allergen_code: Mapped[str] = mapped_column(ForeignKey("allergens.code"), primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="editor")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FoodSource(Base):
    __tablename__ = "food_sources"
    __table_args__ = (
        UniqueConstraint("provider", "external_id", "data_version", name="provider_food_version"),
        CheckConstraint("provider in ('CNF','FDC','MANUAL')", name="provider"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    data_version: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    description_fr: Mapped[str | None] = mapped_column(Text)
    food_state: Mapped[str] = mapped_column(Text, nullable=False, default="raw")
    basis_amount: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False, default=Decimal(100))
    basis_unit: Mapped[str] = mapped_column(Text, nullable=False, default="g")
    rights_class: Mapped[str] = mapped_column(Text, nullable=False)
    imported_at: Mapped[datetime] = timestamp_now()


class FoodNutrient(Base):
    """Missing nutrient = no row or NULL value; `assumed_zero` is distinct from missing (T47)."""

    __tablename__ = "food_nutrients"
    __table_args__ = (
        CheckConstraint("value_basis in ('measured','assumed_zero','calculated')", name="basis"),
        CheckConstraint("value is null or value >= 0", name="value"),
    )
    food_source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("food_sources.id", ondelete="CASCADE"), primary_key=True
    )
    nutrient_code: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    value_basis: Mapped[str] = mapped_column(Text, nullable=False, default="measured")


class IngredientFoodMapping(Base):
    """One reviewed source food per ingredient and state; earlier mappings are kept, not edited."""

    __tablename__ = "ingredient_food_mappings"
    __table_args__ = (
        CheckConstraint("review_status in ('proposed','reviewed','superseded','rejected')", name="review"),
        CheckConstraint("confidence between 0 and 1", name="confidence"),
        Index(
            "one_reviewed_mapping",
            "ingredient_id",
            "food_state",
            unique=True,
            postgresql_where=text("review_status = 'reviewed'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    ingredient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False
    )
    food_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("food_sources.id"), nullable=False)
    food_state: Mapped[str] = mapped_column(Text, nullable=False, default="raw")
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("1.00"))
    method: Mapped[str] = mapped_column(Text, nullable=False, default="manual")
    review_status: Mapped[str] = mapped_column(Text, nullable=False, default="proposed")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    valid_from: Mapped[datetime] = timestamp_now()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    # Re-pointing inserts a new mapping that supersedes the old one; the old row is never edited (T52).
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ingredient_food_mappings.id", name="fk_ingredient_food_mappings_supersedes_id")
    )


class UnitConversion(Base):
    """Ingredient-specific conversion to grams (or ml); no conversion means no exact amount (FR-07)."""

    __tablename__ = "unit_conversions"
    __table_args__ = (
        CheckConstraint("factor > 0", name="factor"),
        UniqueConstraint("ingredient_id", "from_unit", "food_state", name="ingredient_unit_state"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    ingredient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False
    )
    from_unit: Mapped[str] = mapped_column(Text, nullable=False)
    grams: Mapped[Decimal] = mapped_column("factor", Numeric(12, 4), nullable=False)
    food_state: Mapped[str] = mapped_column(Text, nullable=False, default="raw")
    source: Mapped[str] = mapped_column(Text, nullable=False)
    edible_fraction: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal(1))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class ContentRights(Base):
    __tablename__ = "content_rights"
    id: Mapped[uuid.UUID] = uuid_pk()
    owner: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    license_type: Mapped[str] = mapped_column(Text, nullable=False)
    display_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    store_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    offline_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    training_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attribution: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = timestamp_now()


class MediaAsset(Base):
    """Private by default; public only after scanning (D-064, gap 12)."""

    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint(
            "scan_state in ('pending','clean','published','blocked','failed')", name="scan_state"
        ),
        CheckConstraint("visibility in ('private','public')", name="visibility"),
        CheckConstraint("(owner_user_id is not null) <> (content_rights_id is not null)", name="one_owner"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    content_rights_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_rights.id"))
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int | None] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    variants: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    visibility: Mapped[str] = mapped_column(Text, nullable=False, default="private")
    scan_state: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    created_at: Mapped[datetime] = timestamp_now()
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Recipe(Base):
    """Catalog recipes (staff) and user recipes share this table (gap 10 trust tiers)."""

    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint("owner_type in ('catalog','user')", name="owner_type"),
        CheckConstraint("status in ('draft','in_review','published','withdrawn')", name="status"),
        CheckConstraint("trust_tier between 0 and 3", name="tier"),
        CheckConstraint("owner_type = 'catalog' or author_id is not null", name="author"),
    )
    # No INSERT ... RETURNING: the read policy (`app.can_view_recipe`) can't see a row inserted
    # by the same statement, so returning server defaults would fail RLS. Defaults load lazily.
    __mapper_args__ = {"eager_defaults": False}  # noqa: RUF012
    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    owner_type: Mapped[str] = mapped_column(Text, nullable=False, default="catalog")
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"))
    household_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    trust_tier: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    remixed_from_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = timestamp_now()


class RecipeVersion(Base):
    """Immutable once published; cooks and logs reference the exact version (FR-07)."""

    __tablename__ = "recipe_versions"
    __table_args__ = (
        UniqueConstraint("recipe_id", "version_number", name="recipe_version"),
        CheckConstraint("yield_servings > 0", name="yield"),
        CheckConstraint("time_minutes > 0", name="time"),
        CheckConstraint("spice between 0 and 2", name="spice"),
        CheckConstraint("review_state in ('draft','reviewed','rejected')", name="review"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    emoji: Mapped[str | None] = mapped_column(Text)
    cuisine: Mapped[str] = mapped_column(Text, nullable=False)
    meal_types: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    equipment: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    steps: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    yield_servings: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    time_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    spice: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    hero_asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_assets.id"))
    rights_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_rights.id"))
    nutrition_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    review_state: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Set once, when the version is first published; the snapshot is frozen from then on.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nutrition_assumptions: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    created_at: Mapped[datetime] = timestamp_now()


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"
    __table_args__ = (
        CheckConstraint("amount is null or amount > 0", name="amount"),
        CheckConstraint(f"unit in {UNITS}", name="unit"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    recipe_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipe_versions.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"), nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    food_state: Mapped[str] = mapped_column(Text, nullable=False, default="raw")
    optional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    preparation_note: Mapped[str | None] = mapped_column(Text)
    original_text: Mapped[str | None] = mapped_column(Text)
    parse_confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))


class NutrientCodeMap(Base):
    """Provider nutrient id -> CookCircle nutrient code (Part 1d step 3)."""

    __tablename__ = "nutrient_code_map"
    __table_args__ = (
        CheckConstraint("factor > 0", name="factor"),
        CheckConstraint("provider in ('CNF','FDC')", name="provider"),
        UniqueConstraint("provider", "nutrient_code", name="provider"),
    )
    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    source_nutrient_id: Mapped[str] = mapped_column(Text, primary_key=True)
    nutrient_code: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    factor: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, default=Decimal(1))


class FoodImportRun(Base):
    """One row per import of a source release; the importer is idempotent (T46)."""

    __tablename__ = "food_import_runs"
    id: Mapped[uuid.UUID] = uuid_pk()
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    data_version: Mapped[str] = mapped_column(Text, nullable=False)
    source_name: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str | None] = mapped_column(Text)
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime] = timestamp_now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
