import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Cuisine = Literal["indian", "american", "canadian"]
DietPattern = Literal["none", "vegetarian", "eggetarian", "vegan", "jain", "pescatarian"]
Exclusion = Literal["no_beef", "no_pork", "halal"]
Allergen = Literal[
    "peanut", "tree_nut", "milk", "egg", "wheat", "soy", "fish", "shellfish", "sesame", "mustard", "sulphites"
]
ConsentPurpose = Literal["product_analytics", "personalization", "model_training", "marketing_email"]
TargetMode = Literal["none", "more_protein", "custom"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileOut(BaseModel):
    id: uuid.UUID
    display_name: str | None
    locale: str
    time_zone: str
    country: str
    unit_system: str
    status: str
    adult_attested: bool
    onboarded: bool


class ProfilePatch(Strict):
    display_name: str | None = Field(default=None, max_length=50)
    locale: Literal["en-CA", "fr-CA", "en-US"] | None = None
    time_zone: str | None = Field(default=None, max_length=64)
    country: Literal["CA", "US"] | None = None
    unit_system: Literal["metric", "us"] | None = None
    onboarded: bool | None = None


class AgeAttestation(Strict):
    birth_year: int = Field(ge=1900, le=2100)
    install_id: str = Field(min_length=8, max_length=128)


class Preferences(Strict):
    diet_pattern: DietPattern = "none"
    cuisines: list[Cuisine] = Field(default_factory=list, max_length=10)
    exclusions: list[Exclusion] = Field(default_factory=list, max_length=10)
    allergens: list[Allergen] = Field(default_factory=list, max_length=20)
    disliked_ingredient_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    spice_level: int = Field(default=1, ge=0, le=2)
    share_exclusions_with_household: bool = True


class TargetsIn(Strict):
    mode: TargetMode
    kcal: Decimal | None = Field(default=None, ge=1000, le=5000)
    protein_g: Decimal | None = Field(default=None, ge=0, le=400)
    carb_g: Decimal | None = Field(default=None, ge=0, le=800)
    fat_g: Decimal | None = Field(default=None, ge=0, le=300)

    @field_validator("kcal", "protein_g", "carb_g", "fat_g")
    @classmethod
    def whole(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v != v.to_integral_value():
            raise ValueError("use whole numbers")
        return v


class TargetsOut(BaseModel):
    mode: TargetMode
    kcal: Decimal | None
    protein_g: Decimal | None
    carb_g: Decimal | None
    fat_g: Decimal | None
    effective_from: datetime
    implied_kcal: Decimal | None = Field(description="4/4/9 energy implied by the gram targets (FR-04)")


class ConsentState(Strict):
    product_analytics: bool = False
    personalization: bool = False
    model_training: bool = False
    marketing_email: bool = False


class MemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str | None
    role: Literal["owner", "member"]
    joined_at: datetime
    is_me: bool


class HouseholdOut(BaseModel):
    id: uuid.UUID
    name: str
    default_servings: int
    currency: str
    time_zone: str
    pantry_revision: int
    my_role: Literal["owner", "member"]
    members: list[MemberOut]


class HouseholdPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    default_servings: int | None = Field(default=None, ge=1, le=24)


class InviteIn(Strict):
    email: EmailStr


class InviteCreated(BaseModel):
    id: uuid.UUID
    code: str = Field(description="Human-readable code, shown once")
    url: str = Field(description="Universal link, shown once")
    expires_at: datetime


class InviteOut(BaseModel):
    id: uuid.UUID
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None


class AcceptInvite(Strict):
    token: str | None = Field(default=None, max_length=200)
    code: str | None = Field(default=None, max_length=20)


class TransferOwnership(Strict):
    user_id: uuid.UUID


class MeOut(BaseModel):
    profile: ProfileOut
    household: HouseholdOut
    preferences: Preferences
    targets: TargetsOut | None
    consents: ConsentState
    staff_roles: list[str]
    pending_deletion_at: datetime | None


class PrivacyRequestOut(BaseModel):
    id: uuid.UUID
    kind: Literal["export", "delete_account"]
    status: str
    requested_at: datetime
    due_at: datetime
    completed_at: datetime | None


class DeviceTokenIn(Strict):
    token: str = Field(min_length=10, max_length=300)
    platform: Literal["ios", "android"]


class NotificationPref(Strict):
    kind: Literal["cook_reminder", "household", "social", "chat", "digest"]
    channel: Literal["push", "email", "in_app"]
    enabled: bool
    quiet_start: int | None = Field(default=None, ge=0, le=1439)
    quiet_end: int | None = Field(default=None, ge=0, le=1439)
