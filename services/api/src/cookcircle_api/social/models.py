"""Public identity, social graph and posts (gap 8, gap 9, gap 16; migration 0011).

`public_activities` is an explicit, per-post projection of a household cook (D-060). It never
carries pantry, household or intake data; `macro_snapshot` is the recipe's per-serving estimate
and exists only when the author opted in for that post.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, SmallInteger, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from cookcircle_api.db import Base, timestamp_now, uuid_pk


class CIText(UserDefinedType[str]):
    """Case-insensitive text (`citext` lives in the `extensions` schema)."""

    cache_ok = True

    def get_col_spec(self, **kw: Any) -> str:
        return "extensions.citext"


class PublicProfile(Base):
    __tablename__ = "public_profiles"
    __table_args__ = (
        CheckConstraint("handle::text ~ '^[a-z0-9_.]{3,24}$'", name="handle"),
        CheckConstraint("char_length(display_name) between 1 and 50", name="display_name"),
        CheckConstraint("bio is null or char_length(bio) <= 280", name="bio"),
        CheckConstraint(
            "verified_kind is null or verified_kind in ('staff','creator','brand')", name="verified"
        ),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    handle: Mapped[str] = mapped_column(CIText(), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    bio: Mapped[str | None] = mapped_column(Text)
    avatar_media_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL")
    )
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_kind: Mapped[str | None] = mapped_column(Text)
    handle_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class ReservedHandle(Base):
    __tablename__ = "reserved_handles"
    handle: Mapped[str] = mapped_column(CIText(), primary_key=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class HandleHold(Base):
    """A released handle stays held for its previous owner for 14 days (gap 9)."""

    __tablename__ = "handle_holds"
    handle: Mapped[str] = mapped_column(CIText(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    held_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Follow(Base):
    __tablename__ = "follows"
    __table_args__ = (CheckConstraint("follower_id <> followee_id", name="not_self"),)
    follower_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    followee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = timestamp_now()


class FollowRequest(Base):
    __tablename__ = "follow_requests"
    __table_args__ = (
        CheckConstraint("status in ('pending','approved','declined')", name="status"),
        CheckConstraint("requester_id <> target_id", name="not_self"),
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    target_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    created_at: Mapped[datetime] = timestamp_now()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Block(Base):
    __tablename__ = "blocks"
    __table_args__ = (CheckConstraint("blocker_id <> blocked_id", name="not_self"),)
    blocker_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = timestamp_now()


class Mute(Base):
    __tablename__ = "mutes"
    __table_args__ = (CheckConstraint("muter_id <> muted_id", name="not_self"),)
    muter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    muted_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = timestamp_now()


class PublicActivity(Base):
    __tablename__ = "public_activities"
    __table_args__ = (
        CheckConstraint("caption is null or char_length(caption) <= 500", name="caption"),
        CheckConstraint("visibility in ('followers','public','circle')", name="visibility"),
        CheckConstraint("status in ('active','hidden_by_moderation','deleted')", name="status"),
        CheckConstraint("show_macros or macro_snapshot is null", name="macros"),
        CheckConstraint(
            "not is_food_update or (cook_event_id is null and household_id is null "
            "and recipe_version_id is null and macro_snapshot is null and not show_macros "
            "and visibility = 'followers' and caption is not null and caption ~ '[^[:space:]]')",
            name="food_update_projection",
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    author_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    # Internal only (tag eligibility); never serialized.
    household_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("households.id", ondelete="SET NULL"))
    cook_event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cook_events.id", ondelete="SET NULL"))
    recipe_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recipe_versions.id", ondelete="SET NULL")
    )
    caption: Mapped[str | None] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(Text, nullable=False)
    show_macros: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    macro_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    is_food_update: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # Spec 020 (migration 0017): post kind, circle audience and expiry of cooking cards.
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default="cook")
    circle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("circles.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    created_at: Mapped[datetime] = timestamp_now()
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PublicActivityMedia(Base):
    __tablename__ = "public_activity_media"
    __table_args__ = (CheckConstraint("position between 0 and 3", name="position"),)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("public_activities.id", ondelete="CASCADE"), primary_key=True
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media_assets.id"), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)


class ActivityTag(Base):
    __tablename__ = "activity_tags"
    __table_args__ = (CheckConstraint("status in ('pending','accepted','declined')", name="status"),)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("public_activities.id", ondelete="CASCADE"), primary_key=True
    )
    tagged_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    created_at: Mapped[datetime] = timestamp_now()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActivityReaction(Base):
    __tablename__ = "activity_reactions"
    __table_args__ = (CheckConstraint("kind in ('like','yum','want_to_cook')", name="kind"),)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("public_activities.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False, default="like")
    created_at: Mapped[datetime] = timestamp_now()


class ActivityComment(Base):
    """Threaded one level. A deleted comment keeps its row as a tombstone (gap 15)."""

    __tablename__ = "activity_comments"
    __table_args__ = (
        CheckConstraint("body is null or char_length(body) between 1 and 1000", name="body"),
        CheckConstraint("status in ('active','hidden_by_moderation','deleted')", name="status"),
        CheckConstraint("status = 'deleted' or body is not null", name="tombstone"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("public_activities.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("profiles.id", ondelete="SET NULL"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("activity_comments.id", ondelete="CASCADE")
    )
    body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    created_at: Mapped[datetime] = timestamp_now()
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActivityCounter(Base):
    """Written only by the worker from outbox events, never in the request transaction (D-062)."""

    __tablename__ = "activity_counters"
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("public_activities.id", ondelete="CASCADE"), primary_key=True
    )
    reactions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = timestamp_now()


__all__ = [
    "ActivityComment",
    "ActivityCounter",
    "ActivityReaction",
    "ActivityTag",
    "Block",
    "Follow",
    "FollowRequest",
    "HandleHold",
    "Mute",
    "PublicActivity",
    "PublicActivityMedia",
    "PublicProfile",
    "ReservedHandle",
]


class Circle(Base):
    """A private, invite-only group (spec 020; migration 0017 holds the checks and RLS)."""

    __tablename__ = "circles"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False)
    member_cap: Mapped[int] = mapped_column(nullable=False, default=150)
    created_at: Mapped[datetime] = timestamp_now()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
