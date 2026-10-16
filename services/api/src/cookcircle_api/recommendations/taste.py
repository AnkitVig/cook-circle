"""Household taste profile: recency-decayed implicit feedback (D-055)."""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.recommendations.engine import HALF_LIFE_DAYS, SIGNAL


async def apply_taste_updates(
    session: AsyncSession, household_id: uuid.UUID, recipe_id: uuid.UUID, action: str
) -> None:
    """Fold one signal into the profile: weight = old * 0.5^(days/half-life) + delta.

    Callers must have checked `personalization` consent; intake is never a signal.
    """
    strength = SIGNAL.get(action, 0.0)
    if strength == 0.0:
        return
    recipe = (
        await session.execute(
            text(
                "select v.id as version_id, v.cuisine, v.categories, v.meal_types from app.recipes r"
                " join app.recipe_versions v on v.id = r.current_version_id where r.id = :r"
            ),
            {"r": recipe_id},
        )
    ).first()
    if recipe is None:
        return
    core = (
        (
            await session.execute(
                text(
                    "select ri.ingredient_id from app.recipe_ingredients ri join app.ingredients i on i.id = ri.ingredient_id"
                    " where ri.recipe_version_id = :v and not ri.optional and not i.is_staple"
                ),
                {"v": recipe.version_id},
            )
        )
        .scalars()
        .all()
    )
    updates: dict[tuple[str, str], float] = {("cuisine", recipe.cuisine): strength}
    for c in recipe.categories or ():
        updates[("category", c)] = strength * 0.8
    for m in recipe.meal_types or ():
        updates[("meal_type", m)] = strength * 0.3
    for i in core:
        updates[("ingredient", str(i))] = strength * 1.5 / max(1, len(core))
    for (dimension, key), delta in updates.items():
        await session.execute(
            text(
                "insert into app.taste_profiles (household_id, dimension, key, weight, updated_at)"
                " values (:h, :d, :k, :w, now())"
                " on conflict (household_id, dimension, key) do update set"
                " weight = app.taste_profiles.weight"
                "   * power(0.5, extract(epoch from now() - app.taste_profiles.updated_at) / 86400.0 / :hl)"
                "   + excluded.weight,"
                " updated_at = now()"
            ),
            {"h": household_id, "d": dimension, "k": key, "w": delta, "hl": HALF_LIFE_DAYS},
        )
