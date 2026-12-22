"""Community request and response models.

Public serializers carry no intake, targets, weight, pantry or household fields (T36). A post's
`macros` key exists only when its author opted in for that post (T27).
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- profiles -----------------------------------------------------------------------------


class PublicProfileIn(Strict):
    handle: str = Field(min_length=3, max_length=25)
    display_name: str = Field(min_length=1, max_length=50)
    bio: str | None = Field(default=None, max_length=280)
    avatar_media_id: uuid.UUID | None = None
    is_private: bool = False


class PublicProfilePatch(Strict):
    handle: str | None = Field(default=None, min_length=3, max_length=25)
    display_name: str | None = Field(default=None, min_length=1, max_length=50)
    bio: str | None = Field(default=None, max_length=280)
    avatar_media_id: uuid.UUID | None = None
    is_private: bool | None = None


class AuthorOut(BaseModel):
    handle: str
    display_name: str
    avatar_media_id: uuid.UUID | None
    verified_kind: str | None


class MyPublicProfileOut(BaseModel):
    handle: str
    display_name: str
    bio: str | None
    avatar_media_id: uuid.UUID | None
    is_private: bool
    verified_kind: str | None
    handle_change_available_at: datetime | None
    created_at: datetime


class Relationship(BaseModel):
    is_me: bool
    following: bool
    follow_requested: bool
    follows_me: bool
    blocked: bool
    muted: bool


class ProfileOut(BaseModel):
    id: uuid.UUID
    handle: str
    display_name: str
    bio: str | None
    avatar_media_id: uuid.UUID | None
    is_private: bool
    verified_kind: str | None
    followers: int
    following: int
    posts: int | None
    posts_visible: bool
    relationship: Relationship


class HandleAvailability(BaseModel):
    handle: str
    available: bool
    message: str | None


class FollowOut(BaseModel):
    status: Literal["following", "requested", "not_following"]


class ProfileCard(BaseModel):
    handle: str
    display_name: str
    avatar_media_id: uuid.UUID | None
    verified_kind: str | None
    is_private: bool


class FollowRequestOut(BaseModel):
    requester: ProfileCard
    created_at: datetime


# ---- posts --------------------------------------------------------------------------------

Visibility = Literal["followers", "public"]
Audience = Literal["followers", "public", "circle"]
PostKind = Literal["cook", "food_update", "photo", "cooking_tonight", "cooking_week"]
ReactionKind = Literal["like", "yum", "want_to_cook"]


class DishIn(Strict):
    label: str = Field(min_length=1, max_length=80)
    recipe_id: uuid.UUID | None = None


class PostIn(Strict):
    """A cook post (`cook_event_id` set), or one of the share kinds (spec 019, spec 020 FR-001..FR-007).

    `kind` defaults from `cook_event_id`: a cook when set, a food update when null."""

    cook_event_id: uuid.UUID | None
    kind: PostKind | None = None
    caption: str | None = Field(default=None, max_length=500)
    visibility: Audience = "followers"
    circle_id: uuid.UUID | None = None
    show_macros: bool = False
    media_ids: list[uuid.UUID] = Field(default_factory=list, max_length=4)
    tag_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    dishes: list[DishIn] = Field(default_factory=list, max_length=12)
    keep_on_profile: bool = False


class PostPatch(Strict):
    caption: str | None = Field(default=None, max_length=500)
    visibility: Audience | None = None
    show_macros: bool | None = None


class RecipeRef(BaseModel):
    recipe_id: uuid.UUID
    title: str
    emoji: str | None
    community: bool


class MediaRef(BaseModel):
    id: uuid.UUID
    variants: dict[str, Any]


class MacrosOut(BaseModel):
    """The recipe's per-serving estimate, never what anyone ate (gap 8)."""

    basis: Literal["per_serving_recipe_estimate"] = "per_serving_recipe_estimate"
    label: str
    energy_kcal: str | None
    protein_g: str | None
    carb_g: str | None
    fat_g: str | None


class DishOut(BaseModel):
    label: str
    recipe: RecipeRef | None


class CircleRef(BaseModel):
    id: uuid.UUID
    name: str


class Counts(BaseModel):
    reactions: int
    comments: int


class PostOut(BaseModel):
    id: uuid.UUID
    author: AuthorOut
    caption: str | None
    visibility: Audience
    is_food_update: bool = False
    kind: PostKind = "cook"
    circle: CircleRef | None = None
    dishes: list[DishOut] = Field(default_factory=list)
    expires_at: datetime | None = None
    recipe: RecipeRef | None
    media: list[MediaRef]
    tags: list[AuthorOut]
    counts: Counts
    my_reaction: ReactionKind | None
    is_mine: bool
    moderation_state: Literal["hidden_by_moderation", "held_for_review"] | None = None
    created_at: datetime
    edited_at: datetime | None
    # Omitted (not null) unless the author shared macros on this post (T27); the schema stays typed.
    macros: MacrosOut | None = Field(default=None, exclude_if=lambda v: v is None)


class FeedOut(BaseModel):
    items: list[PostOut]
    next_cursor: str | None
    cooked_this_week: list[PostOut] | None = None


class ReactionIn(Strict):
    kind: ReactionKind = "like"


class CommentIn(Strict):
    body: str = Field(min_length=1, max_length=1000)
    parent_id: uuid.UUID | None = None


class CommentOut(BaseModel):
    id: uuid.UUID
    author: AuthorOut | None
    body: str | None
    deleted: bool
    display: str | None
    is_mine: bool
    moderation_state: Literal["hidden_by_moderation"] | None = None
    created_at: datetime
    replies: list["CommentOut"] = Field(default_factory=list)


class TagRequestOut(BaseModel):
    post_id: uuid.UUID
    author: AuthorOut
    created_at: datetime


class SearchOut(BaseModel):
    interstitial: dict[str, Any] | None
    results_withheld: bool
    profiles: list[ProfileCard]
    recipes: list[RecipeRef]
