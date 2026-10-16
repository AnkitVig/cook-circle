"""Service interface the cooking module uses to link a cook to a planned meal (C2-C).

Kept free of cooking imports so `cooking.service` can call it without an import cycle.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError


async def require_open_plan_item(
    session: AsyncSession, *, household_id: uuid.UUID, item_id: uuid.UUID, recipe_id: uuid.UUID
) -> None:
    """The planned meal must be this household's, still planned, and for the recipe being cooked.

    Read-only: the item is marked cooked (and its reservations released) by the `cook.confirmed`
    handler, so the cook transaction never locks plan rows.
    """
    row = (
        await session.execute(
            text(
                "select i.status, v.recipe_id from app.meal_plan_items i"
                " join app.recipe_versions v on v.id = i.recipe_version_id"
                " where i.id = :i and i.household_id = :h"
            ),
            {"i": item_id, "h": household_id},
        )
    ).first()
    if row is None:
        raise ApiError(422, "unknown_meal_plan_item", "That planned meal isn't in your household's plan")
    if row.status != "planned":
        raise ApiError(409, "meal_plan_item_closed", "That planned meal was already cooked or skipped")
    if row.recipe_id != recipe_id:
        raise ApiError(422, "meal_plan_item_mismatch", "That planned meal is for a different recipe")
