"""In-app notifications with 15-minute grouping, and per-kind social preferences (gap 18).

Written only by the worker. Channel master switches and quiet hours stay in
`notification_preferences` (kind `social`); per-kind social toggles live in
`social_notification_prefs` (D-171).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from cookcircle_api.db import Base, timestamp_now, uuid_pk

KINDS = (
    "('reaction','comment','reply','follow','follow_request','tag','system','message','circle','gathering')"
)
PREF_KINDS = "('reaction','comment','reply','follow','follow_request','tag','system','message','message_preview','circle','gathering')"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(f"kind in {KINDS}", name="kind"),
        CheckConstraint("push_state in ('pending','sent','skipped','deferred')", name="push"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    group_key: Mapped[str] = mapped_column(Text, nullable=False)
    actor_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    actor_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    object_ref: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    push_state: Mapped[str] = mapped_column(Text, nullable=False, default="pending")


class SocialNotificationPref(Base):
    __tablename__ = "social_notification_prefs"
    __table_args__ = (
        CheckConstraint(f"kind in {PREF_KINDS}", name="kind"),
        CheckConstraint("channel in ('push','email','in_app')", name="channel"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)


__all__ = ["Notification", "SocialNotificationPref"]
