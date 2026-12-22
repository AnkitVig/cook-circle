"""Active model lookup for serving (shadow or promoted), cached in-process."""

import asyncio
import time
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.ml.predict import TreeModel


@dataclass
class ActiveModel:
    version: str
    status: str
    model: TreeModel


_cache: tuple[float, ActiveModel | None] | None = None
TTL = 60.0


async def active_model(session: AsyncSession) -> ActiveModel | None:
    global _cache
    if _cache and time.monotonic() - _cache[0] < TTL:
        return _cache[1]
    row = (
        await session.execute(
            text(
                "select id, status, artifact_path from app.ml_model_versions"
                " where status in ('promoted', 'shadow') order by (status = 'promoted') desc, created_at desc limit 1"
            )
        )
    ).first()
    model = None
    if row is not None and await asyncio.to_thread(Path(row.artifact_path).exists):
        tree = await asyncio.to_thread(TreeModel.load, row.artifact_path)
        model = ActiveModel(version=row.id, status=row.status, model=tree)
    _cache = (time.monotonic(), model)
    return model


def reset_model_cache() -> None:
    global _cache
    _cache = None
