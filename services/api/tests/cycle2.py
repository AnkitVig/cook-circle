"""Shared helpers for Cycle 2 tests (planning, barcode, receipts). Synthetic data only."""

import io
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from tests.conftest import User

WEEK = "2026-10-19"
MONDAY, TUESDAY = "2026-10-19", "2026-10-20"


@asynccontextmanager
async def switch(owner_sql: Any, key: str, enabled: bool) -> AsyncIterator[None]:
    """Flip a kill switch for one test and always restore the default."""
    from cookcircle_api.common.switches import reset_cache

    await owner_sql(
        "insert into app.feature_switches (key, enabled, reason) values (:k, :e, 'test')"
        " on conflict (key) do update set enabled = excluded.enabled",
        {"k": key, "e": enabled},
    )
    reset_cache()
    try:
        yield
    finally:
        await owner_sql("delete from app.feature_switches where key = :k", {"k": key})
        reset_cache()


async def plan_item(
    user: User, recipe_id: str, *, servings: str = "2", day: str = MONDAY, slot: str = "dinner", **extra: Any
) -> Any:
    return await user.post(
        f"/v1/meal-plans/{WEEK}/items",
        json={"planned_on": day, "meal_slot": slot, "recipe_id": recipe_id, "servings": servings, **extra},
    )


async def availability(user: User) -> dict[str, dict[str, Any]]:
    response = await user.get("/v1/pantry/availability")
    assert response.status_code == 200, response.text
    return {lot["lot_id"]: lot for lot in response.json()["lots"]}


async def movements(owner_sql: Any, household_id: str) -> int:
    rows = await owner_sql(
        "select count(*) from app.inventory_movements where household_id = :h", {"h": household_id}
    )
    return int(rows[0][0])


def png(seed: int | None = None) -> bytes:
    """A tiny synthetic PNG; a different seed gives a different image (and hash)."""
    from PIL import Image

    value = (seed if seed is not None else uuid.uuid4().int) % (256**3)
    img = Image.new("RGB", (24, 16), (value % 256, (value // 256) % 256, (value // 65536) % 256))
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
