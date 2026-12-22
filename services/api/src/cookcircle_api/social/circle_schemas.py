"""Request and response shapes for circles, invite links and gatherings (spec 020)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from cookcircle_api.social.schemas import AuthorOut, RecipeRef, Strict

CircleRole = Literal["owner", "admin", "member"]


class CircleIn(Strict):
    name: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=280)


class CirclePatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=280)


class CircleOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    member_count: int
    member_cap: int
    my_role: CircleRole | None
    my_state: Literal["invited", "active"] | None
    created_at: datetime


class CircleList(BaseModel):
    circles: list[CircleOut]
    invitations: list[CircleOut]


class CircleMemberOut(BaseModel):
    author: AuthorOut
    user_id: uuid.UUID
    role: CircleRole
    joined_at: datetime | None


class UserIdsIn(Strict):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class RoleIn(Strict):
    role: Literal["admin", "member"]


class InviteLinkOut(BaseModel):
    """The token is shown once; only its hash is stored."""

    id: uuid.UUID
    token: str
    path: str
    expires_at: datetime


class RedeemIn(Strict):
    token: str = Field(min_length=20, max_length=200)


class RedeemOut(BaseModel):
    target_kind: Literal["circle", "gathering"]
    target_id: uuid.UUID


# ---- gatherings ---------------------------------------------------------------------------

GatheringKind = Literal["potluck", "lunch", "dinner"]
Course = Literal["main", "side", "dessert", "drinks", "other"]
Rsvp = Literal["going", "maybe", "declined"]
GuestStatus = Literal["none", "pending", "accepted", "waitlisted"]


class SlotIn(Strict):
    course: Course
    label: str = Field(min_length=1, max_length=60)


class GatheringIn(Strict):
    kind: GatheringKind
    title: str = Field(min_length=1, max_length=80)
    details: str | None = Field(default=None, max_length=1000)
    starts_at: datetime
    ends_at: datetime | None = None
    neighbourhood: str = Field(min_length=1, max_length=60)
    address: str = Field(min_length=1, max_length=200)
    guest_limit: int | None = Field(default=None, ge=1, le=50)
    circle_id: uuid.UUID | None = None
    invite_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    slots: list[SlotIn] = Field(default_factory=list, max_length=30)


class GatheringPatch(Strict):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    details: str | None = Field(default=None, max_length=1000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    neighbourhood: str | None = Field(default=None, min_length=1, max_length=60)
    address: str | None = Field(default=None, min_length=1, max_length=200)
    guest_limit: int | None = Field(default=None, ge=1, le=50)


class RsvpIn(Strict):
    rsvp: Rsvp


class DietaryNoteIn(Strict):
    note: str = Field(min_length=1, max_length=280)


class ClaimIn(Strict):
    recipe_id: uuid.UUID | None = None


class SlotOut(BaseModel):
    id: uuid.UUID
    course: Course
    label: str
    claimed_by: AuthorOut | None
    claimed_by_me: bool
    recipe: RecipeRef | None


class GuestOut(BaseModel):
    user_id: uuid.UUID
    author: AuthorOut
    rsvp: Literal["invited", "going", "maybe", "declined"]
    status: GuestStatus
    source: Literal["direct", "circle", "link"] | None = None


class MyGuest(BaseModel):
    rsvp: Literal["invited", "going", "maybe", "declined"]
    status: GuestStatus
    source: Literal["direct", "circle", "link"]
    dietary_note: str | None


class GatheringCounts(BaseModel):
    accepted: int
    waitlisted: int
    pending: int | None = None


class GatheringOut(BaseModel):
    id: uuid.UUID
    kind: GatheringKind
    title: str
    details: str | None
    starts_at: datetime
    ends_at: datetime | None
    neighbourhood: str
    # Only the host and accepted guests receive the exact address (T58).
    address: str | None
    guest_limit: int
    status: Literal["scheduled", "cancelled"]
    host: AuthorOut
    is_host: bool
    circle: dict[str, str] | None
    my_guest: MyGuest | None
    counts: GatheringCounts
    guests: list[GuestOut]
    slots: list[SlotOut]
    conversation_id: uuid.UUID | None


class GatheringCard(BaseModel):
    id: uuid.UUID
    kind: GatheringKind
    title: str
    starts_at: datetime
    neighbourhood: str
    status: Literal["scheduled", "cancelled"]
    host: AuthorOut
    is_host: bool
    my_status: GuestStatus | None
    my_rsvp: Literal["invited", "going", "maybe", "declined"] | None


class DietaryNoteOut(BaseModel):
    user_id: uuid.UUID
    author: AuthorOut
    note: str
