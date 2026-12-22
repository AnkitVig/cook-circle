"""Chat request and response models. Message text appears only in member-only responses."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cookcircle_api.moderation.routes import Reason


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationIn(Strict):
    kind: Literal["direct", "group"] = "direct"
    member_ids: list[uuid.UUID] = Field(min_length=1, max_length=9)
    title: str | None = Field(default=None, min_length=1, max_length=60)


class ConversationMemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    handle: str | None
    role: str
    active: bool


class LastMessage(BaseModel):
    preview: str
    sender_name: str
    created_at: datetime


class ConversationOut(BaseModel):
    id: uuid.UUID
    kind: Literal["direct", "group"]
    title: str | None
    members: list[ConversationMemberOut]
    last_message: LastMessage | None
    unread: int
    muted: bool
    ended: bool
    can_send: bool
    created_at: datetime


class MessageIn(Strict):
    body: str | None = Field(default=None, min_length=1, max_length=2000)
    media_id: uuid.UUID | None = None


class MessageEdit(Strict):
    body: str = Field(min_length=1, max_length=2000)


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    sender_id: uuid.UUID | None
    sender_name: str
    body: str | None
    has_attachment: bool
    deleted: bool
    display: str | None
    is_mine: bool
    created_at: datetime
    edited_at: datetime | None


class MessagePage(BaseModel):
    items: list[MessageOut]
    next_cursor: str | None


class ReadIn(Strict):
    message_id: uuid.UUID


class MuteIn(Strict):
    muted: bool


class MessageReportIn(Strict):
    reason: Reason
    details: str | None = Field(default=None, max_length=1000)


class MessageReportOut(BaseModel):
    id: uuid.UUID
    status: Literal["received"]
    message: str


class ScaleOut(BaseModel):
    """Gap 25 trigger for the chat transport: Realtime plan connection limits."""

    metric: str
    active_members_24h: int
    messages_last_hour: int
    estimated_peak_connections: int
    connection_limit: int
    utilisation: float
    alert: bool
    threshold: float
