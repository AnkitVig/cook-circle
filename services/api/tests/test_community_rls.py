"""Database-level guards behind the community API (privacy review of E12-E15; D-162, D-175).

These go straight through the restricted API role with RLS, as a compromised code path would.
"""

from typing import Any

import pytest
from sqlalchemy import text

from cookcircle_api.db import scoped_session
from cookcircle_api.worker import drain
from tests.conftest import User
from tests.social_helpers import cook_event, follow, member, post, public_recipe, set_switches


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


async def as_user(user: User, sql: str, params: dict[str, Any]) -> Any:
    async with scoped_session(user.id) as session:
        return await session.execute(text(sql), params)


async def test_authors_cannot_unhide_moderated_posts_or_rewrite_others_comments(
    new_user, owner_sql, staff
) -> None:
    author, _ = await member(new_user)
    other, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    comment = (await other.post(f"/v1/posts/{p['id']}/comments", json={"body": "Original words"})).json()
    await owner_sql(
        "update app.public_activities set status = 'hidden_by_moderation' where id = :i", {"i": p["id"]}
    )
    with pytest.raises(Exception, match="not allowed"):
        await as_user(
            author, "update app.public_activities set status = 'active' where id = :i", {"i": p["id"]}
        )
    with pytest.raises(Exception, match="not allowed"):
        await as_user(
            author,
            "update app.activity_comments set body = 'Edited by post author' where id = :i",
            {"i": comment["id"]},
        )
    # Deleting is still allowed for both.
    await as_user(author, "update app.public_activities set status = 'deleted' where id = :i", {"i": p["id"]})


async def test_authors_cannot_skip_tier_2_checks(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    created = await author.post(
        "/v1/ugc/recipes",
        json={
            "title": "Skip",
            "steps": ["Stir"],
            "yield_servings": 1,
            "time_minutes": 5,
            "ingredient_lines": [],
        },
    )
    rid = created.json()["id"]
    with pytest.raises(Exception, match="raise this tier"):
        await as_user(
            author, "update app.recipes set trust_tier = 2, status = 'published' where id = :r", {"r": rid}
        )
    with pytest.raises(Exception, match="not allowed"):
        await as_user(
            author, "update app.ugc_recipe_state set check_status = 'passed' where recipe_id = :r", {"r": rid}
        )


async def test_owners_read_decisions_but_never_evidence(new_user, owner_sql) -> None:
    author, _ = await member(new_user)
    reporter, _ = await member(new_user)
    p = await post(author, await cook_event(owner_sql, author))
    await reporter.post("/v1/reports", json={"target_type": "post", "target_id": p["id"], "reason": "spam"})
    rows = (await as_user(author, "select evidence from app.moderation_cases", {})).all()
    assert rows == []
    assert (await author.get("/v1/me/moderation")).json() == []  # open reports are never revealed


async def test_handle_history_and_declined_tags_and_private_follows(new_user, owner_sql) -> None:
    user, old = await member(new_user)
    await user.patch("/v1/me/public-profile", json={"handle": f"x{old}"[:24]})
    stranger, _ = await member(new_user)
    assert (
        await as_user(stranger, "select * from app.handle_holds where handle::text = :h", {"h": old})
    ).all() == []
    private, _ = await member(new_user, private=True)
    with pytest.raises(Exception, match="row-level security"):
        await as_user(
            stranger,
            "insert into app.follows (follower_id, followee_id) values (:a, :b)",
            {"a": str(stranger.id), "b": str(private.id)},
        )


async def test_followers_only_recipe_cannot_go_public_by_remix(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    source = await public_recipe(owner_sql, author, tier=1)
    fan, _ = await member(new_user)
    await follow(fan, author_h)
    remix = (await fan.post(f"/v1/ugc/recipes/{source}/remix")).json()
    await fan.put(f"/v1/ugc/recipes/{remix['id']}/tier", json={"tier": 2})
    await drain()
    state = (await fan.get(f"/v1/ugc/recipes/{remix['id']}")).json()
    assert state["checks"]["status"] == "in_review" and state["trust_tier"] == 0
