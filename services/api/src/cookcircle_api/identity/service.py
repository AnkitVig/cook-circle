"""Identity queries reused by other modules (preferences, constraints, consent)."""

import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.identity.models import ConsentEvent, DietPreferences, NutritionTarget, UserExclusion

POLICY_VERSION = "2026-10-15"


@dataclass
class EffectivePrefs:
    """What the recommender may use: the caller's own preferences plus shared household constraints."""

    diet_pattern: str = "none"
    cuisines: list[str] = field(default_factory=list)
    spice_level: int = 1
    exclusions: set[str] = field(default_factory=set)
    allergens: set[str] = field(default_factory=set)
    disliked_ingredient_ids: set[uuid.UUID] = field(default_factory=set)
    household_allergens: set[str] = field(default_factory=set)
    household_exclusions: set[str] = field(default_factory=set)


async def current_consents(session: AsyncSession, user_id: uuid.UUID) -> dict[str, bool]:
    rows = (
        await session.execute(
            text(
                "select distinct on (purpose) purpose, granted from app.consent_events"
                " where user_id = :u order by purpose, recorded_at desc"
            ),
            {"u": user_id},
        )
    ).all()
    state = {
        "product_analytics": False,
        "personalization": False,
        "model_training": False,
        "marketing_email": False,
    }
    state.update({r.purpose: r.granted for r in rows})
    return state


async def record_consents(session: AsyncSession, user_id: uuid.UUID, wanted: dict[str, bool]) -> None:
    current = await current_consents(session, user_id)
    for purpose, granted in wanted.items():
        if current.get(purpose) != granted:
            session.add(
                ConsentEvent(user_id=user_id, purpose=purpose, granted=granted, policy_version=POLICY_VERSION)
            )


async def load_preferences(session: AsyncSession, user_id: uuid.UUID) -> EffectivePrefs:
    prefs = EffectivePrefs()
    row = await session.get(DietPreferences, user_id)
    if row:
        prefs.diet_pattern = row.diet_pattern
        prefs.cuisines = list(row.preferred_cuisines)
        prefs.spice_level = row.spice_level
        prefs.disliked_ingredient_ids = set(row.disliked_ingredient_ids)
    # RLS returns the caller's own exclusions plus those other members chose to share.
    for ex in (await session.execute(select(UserExclusion))).scalars():
        mine = ex.user_id == user_id
        if ex.kind == "allergen":
            (prefs.allergens if mine else prefs.household_allergens).add(ex.value)
        elif ex.kind == "exclusion":
            (prefs.exclusions if mine else prefs.household_exclusions).add(ex.value)
        elif ex.kind == "ingredient" and mine:
            prefs.disliked_ingredient_ids.add(uuid.UUID(ex.value))
    return prefs


async def current_targets(session: AsyncSession, user_id: uuid.UUID) -> NutritionTarget | None:
    return (
        await session.execute(
            select(NutritionTarget).where(
                NutritionTarget.user_id == user_id, NutritionTarget.effective_to.is_(None)
            )
        )
    ).scalar_one_or_none()


def implied_kcal(t: NutritionTarget | None) -> Decimal | None:
    if t is None or None in (t.protein_g, t.carb_g, t.fat_g):
        return None
    assert t.protein_g is not None and t.carb_g is not None and t.fat_g is not None
    return t.protein_g * 4 + t.carb_g * 4 + t.fat_g * 9
