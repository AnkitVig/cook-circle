"""Identity, households, preferences, targets and privacy records (§11, FR-01, FR-02, FR-04)."""

import uuid
from datetime import datetime
from decimal import Decimal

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
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class Profile(Base):
    """One row per auth user. `id` equals the identity provider's subject."""

    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint("status in ('active','suspended','deleting','deleted')", name="status"),
        CheckConstraint("unit_system in ('metric','us')", name="unit_system"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(Text, nullable=False, default="en-CA")
    time_zone: Mapped[str] = mapped_column(Text, nullable=False, default="America/Toronto")
    country: Mapped[str] = mapped_column(Text, nullable=False, default="CA")
    unit_system: Mapped[str] = mapped_column(Text, nullable=False, default="metric")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    adult_attested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = timestamp_now()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Household(Base):
    __tablename__ = "households"
    __table_args__ = (
        CheckConstraint("default_servings between 1 and 24", name="servings"),
        CheckConstraint("pantry_revision >= 0", name="revision"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    default_servings: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    currency: Mapped[str] = mapped_column(Text, nullable=False, default="CAD")
    time_zone: Mapped[str] = mapped_column(Text, nullable=False, default="America/Toronto")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    pantry_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = timestamp_now()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HouseholdMember(Base):
    __tablename__ = "household_members"
    __table_args__ = (
        CheckConstraint("role in ('owner','member')", name="role"),
        CheckConstraint("status in ('active','left','removed')", name="status"),
        Index(
            "one_active_household_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    joined_at: Mapped[datetime] = timestamp_now()
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HouseholdInvite(Base):
    """Only digests are stored; the raw token travels once in the invite email/link."""

    __tablename__ = "household_invites"
    id: Mapped[uuid.UUID] = uuid_pk()
    household_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("households.id", ondelete="CASCADE"), nullable=False
    )
    email_digest: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    code_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    invited_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = timestamp_now()


class DietPreferences(Base):
    __tablename__ = "diet_preferences"
    __table_args__ = (
        CheckConstraint(
            "diet_pattern in ('none','vegetarian','eggetarian','vegan','jain','pescatarian')", name="pattern"
        ),
        CheckConstraint("spice_level between 0 and 2", name="spice"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    diet_pattern: Mapped[str] = mapped_column(Text, nullable=False, default="none")
    preferred_cuisines: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    disliked_ingredient_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    spice_level: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = timestamp_now()


class UserExclusion(Base):
    """Structured exclusions: allergens, diet exclusions (no_beef, halal) or a specific ingredient."""

    __tablename__ = "user_exclusions"
    __table_args__ = (CheckConstraint("kind in ('allergen','exclusion','ingredient')", name="kind"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text, primary_key=True)
    share_for_household_cooking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = timestamp_now()


class NutritionTarget(Base):
    """Versioned by effective date; changes never rewrite history (FR-04)."""

    __tablename__ = "nutrition_targets"
    __table_args__ = (
        CheckConstraint("mode in ('none','more_protein','custom')", name="mode"),
        CheckConstraint("kcal is null or kcal between 0 and 10000", name="kcal"),
        CheckConstraint(
            "coalesce(protein_g,0) >= 0 and coalesce(carb_g,0) >= 0 and coalesce(fat_g,0) >= 0", name="macros"
        ),
        CheckConstraint("effective_to is null or effective_to > effective_from", name="range"),
        Index("targets_current", "user_id", unique=True, postgresql_where=text("effective_to is null")),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    kcal: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    protein_g: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    carb_g: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    fat_g: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(Text, nullable=False, default="user")


class ConsentEvent(Base):
    """Append-only consent evidence per purpose (gap 1)."""

    __tablename__ = "consent_events"
    __table_args__ = (
        CheckConstraint(
            "purpose in ('product_analytics','personalization','model_training','marketing_email')",
            name="purpose",
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = timestamp_now()


class PrivacyRequest(Base):
    __tablename__ = "privacy_requests"
    __table_args__ = (
        CheckConstraint("kind in ('export','delete_account')", name="kind"),
        CheckConstraint("status in ('pending','processing','completed','cancelled','failed')", name="status"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    requested_at: Mapped[datetime] = timestamp_now()
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_location: Mapped[str | None] = mapped_column(Text)


class DeviceToken(Base):
    __tablename__ = "device_tokens"
    __table_args__ = (CheckConstraint("platform in ('ios','android')", name="platform"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    token: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    platform: Mapped[str] = mapped_column(Text, nullable=False)
    last_seen_at: Mapped[datetime] = timestamp_now()
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (CheckConstraint("channel in ('push','email','in_app')", name="channel"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    quiet_start: Mapped[int | None] = mapped_column(SmallInteger)  # minutes after local midnight
    quiet_end: Mapped[int | None] = mapped_column(SmallInteger)


class DeviceAttestation(Base):
    __tablename__ = "device_attestations"
    __table_args__ = (
        CheckConstraint("platform in ('ios','android')", name="platform"),
        CheckConstraint("verdict in ('valid','invalid','unverified')", name="verdict"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    platform: Mapped[str] = mapped_column(Text, nullable=False)
    key_id: Mapped[str | None] = mapped_column(Text)
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    verified_at: Mapped[datetime] = timestamp_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AttestationChallenge(Base):
    __tablename__ = "attestation_challenges"
    nonce_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StaffRole(Base):
    """Staff roles for the admin app (D-023). Granted only by an admin, always audited."""

    __tablename__ = "staff_roles"
    __table_args__ = (
        CheckConstraint(
            "role in ('editor','nutrition_reviewer','support','trust_safety','admin')", name="role"
        ),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, primary_key=True)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    granted_at: Mapped[datetime] = timestamp_now()


class AgeGateBlock(Base):
    """Install-scoped 24 h lockout after an under-18 entry (T38). Stores no birth year."""

    __tablename__ = "age_gate_blocks"
    install_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    blocked_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


__all__ = [
    "AgeGateBlock",
    "AttestationChallenge",
    "ConsentEvent",
    "DeviceAttestation",
    "DeviceToken",
    "DietPreferences",
    "Household",
    "HouseholdInvite",
    "HouseholdMember",
    "NotificationPreference",
    "NutritionTarget",
    "PrivacyRequest",
    "Profile",
    "StaffRole",
    "UserExclusion",
]
