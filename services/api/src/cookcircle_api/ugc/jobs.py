"""Tier 2 automated checks in the worker (gap 10, gap 11, gap 13). Idempotent.

Text moderation (the diet-safety watch list) and a MinHash near-duplicate check against
published catalog and community recipes. A pass publishes the recipe at Tier 2; a match sends it
to human review (never an automatic block). The structural checks (a step, a mapped ingredient,
clean media) already ran synchronously in the API.
"""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.moderation import minhash, watchlist
from cookcircle_api.moderation.service import open_case
from cookcircle_api.notifications.inbox import deliver


async def tier_check(session: AsyncSession, payload: dict[str, Any]) -> None:
    r = (
        await session.execute(
            text(
                "select r.id, r.author_id, r.status, r.remixed_from_id, v.title, v.summary, v.steps,"
                " s.requested_tier, s.check_status from app.recipes r"
                " join app.recipe_versions v on v.id = r.current_version_id"
                " join app.ugc_recipe_state s on s.recipe_id = r.id"
                " where r.id = :r for update of s"
            ),
            {"r": payload["recipe_id"]},
        )
    ).first()
    if r is None or r.status == "withdrawn" or r.check_status != "pending" or r.requested_tier not in (1, 2):
        return
    steps = list(r.steps or [])
    text_hits = watchlist.matches(r.title, r.summary, *steps)
    corpus = [
        (str(row.id), row.body)
        for row in (
            await session.execute(
                text(
                    "select r2.id, array_to_string(v2.steps, ' ') as body from app.recipes r2"
                    " join app.recipe_versions v2 on v2.id = r2.current_version_id"
                    " where r2.id <> :r and r2.status = 'published'"
                    " and (r2.owner_type = 'catalog' or r2.trust_tier >= 1)"
                ),
                {"r": r.id},
            )
        ).all()
    ]
    match_id, score = minhash.best_match(minhash.method_text(steps), corpus)
    duplicate = score >= minhash.THRESHOLD
    results: dict[str, Any] = {
        "text_moderation": "review" if text_hits else "passed",
        "near_duplicate": "review" if duplicate else "passed",
        "failed": [],
    }
    if text_hits or duplicate:
        await open_case(
            session,
            target_type="recipe",
            target_id=r.id,
            owner_id=r.author_id,
            source="watchlist" if text_hits else "duplicate_check",
            priority="high" if text_hits else "normal",
            reason="tier_2_review",
            evidence={
                "watchlist_terms": text_hits,
                "near_duplicate_of": match_id if duplicate else None,
                "similarity": round(score, 3),
            },
        )
        status = "in_review"
        await deliver(
            session,
            recipient_id=r.author_id,
            kind="system",
            group_key=f"system:recipe_review:{r.id}",
            object_ref=f"recipe:{r.id}",
            data={"message_key": "recipe_review"},
        )
    else:
        status = "passed"
        await session.execute(
            text(
                "update app.recipes set trust_tier = :t, status = 'published',"
                " published_at = coalesce(published_at, now()) where id = :r"
            ),
            {"t": r.requested_tier, "r": r.id},
        )
    await session.execute(
        text(
            "update app.ugc_recipe_state set check_status = :s, check_results = cast(:c as jsonb),"
            " near_duplicate_score = :n, updated_at = now() where recipe_id = :r"
        ),
        {"s": status, "c": _json(results), "n": round(score, 3), "r": r.id},
    )


def _json(value: Any) -> str:
    return json.dumps(value, default=str)


JOB_HANDLERS = {"ugc.tier_check": tier_check}
