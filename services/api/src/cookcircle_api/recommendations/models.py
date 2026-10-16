"""Recommendation sessions, exposures, feedback and learned signals (§11, §13, D-055)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class RecommendationSession(Base):
    __tablename__ = "recommendation_sessions"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    context_hash: Mapped[str] = mapped_column(Text, nullable=False)
    pantry_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    catalog_version: Mapped[str] = mapped_column(Text, nullable=False)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    ranking_mode: Mapped[str] = mapped_column(Text, nullable=False)
    experiment_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = timestamp_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecommendationImpression(Base):
    """Actual exposures, with the feature vector used, for later learning-to-rank (D-055)."""

    __tablename__ = "recommendation_impressions"
    __table_args__ = (UniqueConstraint("session_id", "row_key", "rank", name="session_row_rank"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    recipe_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipe_versions.id"), nullable=False)
    row_key: Mapped[str] = mapped_column(Text, nullable=False)
    rank: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    propensity: Mapped[Decimal | None] = mapped_column(Numeric(6, 5))
    explanation_facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    shadow_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    shown_at: Mapped[datetime] = timestamp_now()


class RecommendationFeedback(Base):
    __tablename__ = "recommendation_feedback"
    __table_args__ = (
        CheckConstraint(
            "action in ('open','dwell','save','unsave','skip','hide','cook','undo')", name="action"
        ),
        Index("feedback_by_user_time", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    impression_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recommendation_impressions.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recipes.id", ondelete="CASCADE"), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = timestamp_now()


class RecipeHide(Base):
    """Explicit "don't show me this" (FR-06). Undoable; skip never lands here."""

    __tablename__ = "recipe_hides"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = timestamp_now()


class TasteProfile(Base):
    """Recency-decayed affinities learned from implicit feedback (D-055). Household-scoped."""

    __tablename__ = "taste_profiles"
    __table_args__ = (
        CheckConstraint("dimension in ('cuisine','category','ingredient','meal_type')", name="dim"),
    )
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), primary_key=True
    )
    dimension: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    weight: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False, default=Decimal(0))
    updated_at: Mapped[datetime] = timestamp_now()


class RecipeStats(Base):
    """Aggregates from consenting households only, refreshed by the worker (D-055)."""

    __tablename__ = "recipe_stats"
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    country: Mapped[str] = mapped_column(Text, primary_key=True)
    impressions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    opens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    saves: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cooks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    trending_score: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False, default=Decimal(0))
    distinct_households_7d: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = timestamp_now()


class RecipeSimilarity(Base):
    """Item-to-item neighbours for "Because you cooked …" (ingredient Jaccard + co-cook)."""

    __tablename__ = "recipe_similarity"
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    neighbour_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recipes.id", ondelete="CASCADE"), primary_key=True
    )
    score: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
