"""Training dataset from logged exposures (E16-T01/T02, gap 19).

Only users whose *current* `model_training` consent is granted contribute. Labels are graded
outcomes within 48 h of the exposure: cooked 3, saved 2, opened 1, otherwise 0. The file holds
pseudonymous group keys only; per-user lineage is stored in the database so deleted or
withdrawn users are excluded from the next build.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.ml.predict import FEATURES, vectorize
from cookcircle_api.settings import get_settings


class DatasetConsentError(RuntimeError):
    """T44: a training row belongs to a user without current model_training consent."""


@dataclass
class Dataset:
    version: str
    rows: list[dict[str, Any]]
    path: Path
    user_ids: set[str]


QUERY = """
with consenting as (
  select user_id from (
    select distinct on (user_id) user_id, granted from app.consent_events
    where purpose = 'model_training' order by user_id, recorded_at desc
  ) c where granted
),
labels as (
  select i.id as impression_id,
    max(case f.action when 'cook' then 3 when 'save' then 2 when 'open' then 1 else 0 end) as label
  from app.recommendation_impressions i
  join app.recommendation_feedback f on f.user_id = i.user_id and f.recipe_id = i.recipe_id
    and f.created_at between i.shown_at and i.shown_at + interval '48 hours'
  group by i.id
)
select i.id, i.session_id, i.user_id, s.household_id, i.shown_at, i.rank, i.score, i.features, i.propensity,
  coalesce(l.label, 0) as label
from app.recommendation_impressions i
join app.recommendation_sessions s on s.id = i.session_id
join consenting c on c.user_id = i.user_id
left join labels l on l.impression_id = i.id
where i.row_key = 'today'
order by i.shown_at, i.session_id, i.rank
"""


async def _consenting(session: AsyncSession, user_ids: set[str]) -> set[str]:
    rows = (
        (
            await session.execute(
                text(
                    "select user_id::text from (select distinct on (user_id) user_id, granted from app.consent_events"
                    " where purpose = 'model_training' and user_id = any(cast(:ids as uuid[]))"
                    " order by user_id, recorded_at desc) c where granted"
                ),
                {"ids": list(user_ids)},
            )
        )
        .scalars()
        .all()
    )
    return set(rows)


def _group_key(household_id: str) -> str:
    salt = get_settings().analytics_salt.get_secret_value()
    return hashlib.sha256(f"{salt}:{household_id}".encode()).hexdigest()[:16]


async def build_dataset(session: AsyncSession, out_dir: Path | None = None) -> Dataset:
    raw = (await session.execute(text(QUERY))).all()
    users = {str(r.user_id) for r in raw}
    allowed = await _consenting(session, users)
    if users - allowed:  # defence in depth: the query already filtered; never train on them
        raise DatasetConsentError(f"{len(users - allowed)} users lack model_training consent")
    rows = [
        {
            "group": str(r.session_id),
            "household": _group_key(str(r.household_id)),
            "shown_at": r.shown_at.isoformat(),
            "rank": r.rank,
            "baseline_score": float(r.score),
            "propensity": float(r.propensity) if r.propensity is not None else None,
            "x": vectorize(r.features),
            "label": int(r.label),
        }
        for r in raw
    ]
    version = (
        "ds-" + hashlib.sha256(json.dumps([str(r.id) for r in raw] + FEATURES).encode()).hexdigest()[:12]
    )
    out_dir = out_dir or Path(get_settings().model_dir).parent / "datasets"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{version}.jsonl"
    with path.open("w") as fh:
        for row in rows:
            fh.write(json.dumps(row, allow_nan=True) + "\n")
    await session.execute(
        text(
            "insert into app.ml_dataset_versions (id, row_count, feature_names) values (:v, :n, :f)"
            " on conflict (id) do nothing"
        ),
        {"v": version, "n": len(rows), "f": FEATURES},
    )
    for user_id in users:
        await session.execute(
            text(
                "insert into app.ml_dataset_lineage (dataset_version, user_id) values (:v, :u) on conflict do nothing"
            ),
            {"v": version, "u": user_id},
        )
    return Dataset(version=version, rows=rows, path=path, user_ids=users)
