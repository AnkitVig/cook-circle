"""Synthetic interaction generator for exercising the ML pipeline locally (never in staging/prod).

Creates clearly labelled synthetic households that consent to model training, and logs
exposures whose outcomes follow a hidden utility, so the pipeline can be run end to end.
"""

import json
import random
import uuid
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.ops import utcnow
from cookcircle_api.ml.predict import FEATURES


async def simulate(
    session: AsyncSession, *, households: int = 40, sessions_each: int = 15, seed: int = 11
) -> int:
    rng = random.Random(seed)  # noqa: S311 - synthetic data only
    recipes = (
        await session.execute(
            text(
                "select r.id, r.current_version_id from app.recipes r where r.status = 'published'"
                " and r.trust_tier = 3 and r.current_version_id is not null"
            )
        )
    ).all()
    if len(recipes) < 5:
        raise RuntimeError("seed the catalog first (make seed)")
    written = 0
    for h in range(households):
        user_id = uuid.uuid4()
        await session.execute(
            text("insert into app.profiles (id, display_name, country) values (:u, :n, 'CA')"),
            {"u": user_id, "n": f"Synthetic household {h}"},
        )
        household_id = (
            await session.execute(
                text("insert into app.households (name) values ('Synthetic kitchen') returning id")
            )
        ).scalar_one()
        await session.execute(
            text("insert into app.household_members (household_id, user_id, role) values (:h, :u, 'owner')"),
            {"h": household_id, "u": user_id},
        )
        for purpose in ("personalization", "model_training"):
            await session.execute(
                text(
                    "insert into app.consent_events (user_id, purpose, granted, policy_version)"
                    " values (:u, :p, true, 'synthetic')"
                ),
                {"u": user_id, "p": purpose},
            )
        taste_bias = rng.random()
        for s in range(sessions_each):
            shown_at = utcnow() - timedelta(days=rng.randint(1, 60), minutes=s)
            session_id = (
                await session.execute(
                    text(
                        "insert into app.recommendation_sessions (user_id, household_id, mode, context, context_hash,"
                        " pantry_revision, catalog_version, policy_version, ranking_mode, expires_at, created_at)"
                        " values (:u, :h, 'allow_missing', '{}'::jsonb, 'synthetic', 0, 'synthetic', 'synthetic',"
                        " 'personalized', :t, :t) returning id"
                    ),
                    {"u": user_id, "h": household_id, "t": shown_at},
                )
            ).scalar_one()
            for rank, (recipe_id, version_id) in enumerate(rng.sample(recipes, 5)):
                f = {name: rng.random() for name in FEATURES}
                f["missing_count"] = float(rng.randint(0, 3))
                # Hidden utility the ranker should discover: pantry fit and taste matter most.
                utility = (
                    1.6 * f["pantry"]
                    + 1.2 * f["taste"] * (0.5 + taste_bias)
                    + 0.4 * f["time"]
                    - 0.3 * f["missing_count"]
                    + rng.gauss(0, 0.3)
                )
                f["base"] = 0.3 * f["pantry"] + 0.15 * f["taste"] + 0.1 * f["time"] + 0.45 * rng.random()
                impression_id = (
                    await session.execute(
                        text(
                            "insert into app.recommendation_impressions (session_id, user_id, recipe_id,"
                            " recipe_version_id, row_key, rank, source, score, features, propensity,"
                            " explanation_facts, shown_at) values (:s, :u, :r, :v, 'today', :rank, 'synthetic',"
                            " :score, cast(:f as jsonb), 1, '{}'::jsonb, :t) returning id"
                        ),
                        {
                            "s": session_id,
                            "u": user_id,
                            "r": recipe_id,
                            "v": version_id,
                            "rank": rank,
                            "score": round(f["base"], 4),
                            "f": json.dumps(f),
                            "t": shown_at,
                        },
                    )
                ).scalar_one()
                action = (
                    "cook"
                    if utility > 2.1
                    else "save"
                    if utility > 1.7
                    else "open"
                    if utility > 1.3
                    else None
                )
                if action:
                    await session.execute(
                        text(
                            "insert into app.recommendation_feedback (impression_id, user_id, household_id,"
                            " recipe_id, action, created_at) values (:i, :u, :h, :r, :a, :t)"
                        ),
                        {
                            "i": impression_id,
                            "u": user_id,
                            "h": household_id,
                            "r": recipe_id,
                            "a": action,
                            "t": shown_at + timedelta(hours=1),
                        },
                    )
                written += 1
    return written
