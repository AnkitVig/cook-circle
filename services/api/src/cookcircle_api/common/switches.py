"""Kill switches (D-041). Defaults are safe: later-cycle features start disabled (D-090)."""

import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.models import FeatureSwitch

DEFAULTS: dict[str, bool] = {
    "ai.explainer.enabled": True,
    "ai.ranker.enabled": False,
    "ml.ranker.enabled": False,
    "ml.ranker.shadow": True,
    "recommendations.exploration.enabled": True,
    "receipts.import.enabled": False,
    "barcode.lookup.enabled": False,
    "planning.enabled": True,
    "social.enabled": False,
    "social.posting.enabled": False,
    "social.for_you.enabled": False,
    "social.circles.enabled": False,
    "social.gatherings.enabled": False,
    "ugc.recipes.enabled": False,
    "chat.enabled": False,
    "chat.attachments.enabled": False,
    "billing.enabled": False,
    "grocery.handoff.enabled": False,
    "notifications.push.enabled": True,
}

_CACHE_TTL = 30.0
_cache: tuple[float, dict[str, bool]] | None = None


async def load_switches(session: AsyncSession, *, fresh: bool = False) -> dict[str, bool]:
    global _cache
    if _cache and not fresh and time.monotonic() - _cache[0] < _CACHE_TTL:
        return _cache[1]
    rows = (await session.execute(select(FeatureSwitch.key, FeatureSwitch.enabled))).all()
    values = {**DEFAULTS, **{k: v for k, v in rows}}
    _cache = (time.monotonic(), values)
    return values


async def is_enabled(session: AsyncSession, key: str) -> bool:
    return (await load_switches(session)).get(key, False)


def reset_cache() -> None:
    global _cache
    _cache = None
