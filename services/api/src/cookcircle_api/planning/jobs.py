"""Worker wiring for planning: a cook that fulfils a planned meal closes it (C2-C)."""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.planning.service import mark_cooked


async def on_cook_confirmed(session: AsyncSession, payload: dict[str, Any]) -> None:
    """Queue the plan update as its own job: the outbox relay batch must not hold plan-row locks
    while later events in the batch make network calls (constitution V)."""
    if not payload.get("meal_plan_item_id"):
        return
    await session.execute(
        text(
            "insert into app.jobs (kind, payload, dedupe_key) values ('planning.mark_cooked', cast(:p as jsonb), :d)"
            " on conflict (dedupe_key) do nothing"
        ),
        {
            "p": json.dumps(
                {k: payload.get(k) for k in ("meal_plan_item_id", "household_id", "cook_event_id")}
            ),
            "d": f"plan-cooked:{payload.get('cook_event_id')}",
        },
    )


TOPIC_HANDLERS = {"cook.confirmed": [on_cook_confirmed]}
JOB_HANDLERS = {"planning.mark_cooked": mark_cooked}
