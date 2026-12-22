"""Recommendations over real Postgres: FR-05, FR-06, T22, T31, consent gating (D-055)."""

import pytest

from cookcircle_api.recommendations.data import reset_catalog_cache
from cookcircle_api.worker import drain
from tests.conftest import User
from tests.rec_fixtures import rid, seed_rec_catalog, stock


@pytest.fixture(autouse=True)
async def catalog(owner_sql) -> None:
    await seed_rec_catalog(owner_sql)
    reset_catalog_cache()


async def household_of(user: User) -> str:
    return (await user.get("/v1/household")).json()["id"]


def recipe_slugs(body: dict) -> set[str]:
    out = {c["slug"] for c in body["today"]}
    for row in body["rows"]:
        out |= {c["slug"] for c in row["items"]}
    return out


async def test_recommends_from_pantry_and_logs_impressions(new_user, owner_sql) -> None:
    user: User = await new_user()
    await stock(owner_sql, await household_of(user), "rx_rice", "rx_salt", "rx_tomato", "rx_onion")
    response = await user.post("/v1/recommendations", json={"mode": "use_what_we_have"})
    assert response.status_code == 200, response.text
    body = response.json()
    slugs = [c["slug"] for c in body["today"]]
    assert set(slugs) == {"rx_jeera_rice", "rx_tomato_rice"}
    assert body["ranking_mode"] == "deterministic" and body["personalized"] is False
    card = body["today"][0]
    assert card["coverage"]["missing"] == [] and card["reason"]["key"].startswith("reason.")
    for c in body["today"]:  # regression: staples once made this negative
        assert 0 <= c["coverage"]["have"] <= c["coverage"]["in_kitchen"] <= c["coverage"]["total"]
    jeera = next(c for c in body["today"] if c["slug"] == "rx_jeera_rice")
    assert jeera["coverage"] == {**jeera["coverage"], "have": 2, "in_kitchen": 2, "total": 2}
    logged = await owner_sql(
        "select count(*) from app.recommendation_impressions where session_id = :s", {"s": body["session_id"]}
    )
    assert logged[0][0] >= len(slugs)


async def test_allergies_shared_by_household_member_are_respected(new_user, owner_sql) -> None:
    owner: User = await new_user()
    code = (await owner.post("/v1/household/invites", json={"email": "m@example.com"})).json()["code"]
    member: User = await new_user()
    await member.post("/v1/invites/accept", json={"code": code})
    await member.put("/v1/me/preferences", json={"allergens": ["milk", "peanut"]})
    await stock(
        owner_sql,
        await household_of(owner),
        "rx_paneer",
        "rx_spinach",
        "rx_onion",
        "rx_salt",
        "rx_oats",
        "rx_peanut_butter",
    )
    body = (await owner.post("/v1/recommendations", json={})).json()
    assert not recipe_slugs(body) & {"rx_palak_paneer", "rx_pb_oats"}


async def test_hide_and_skip_today_with_undo(new_user, owner_sql) -> None:
    user: User = await new_user()
    await stock(owner_sql, await household_of(user), "rx_rice", "rx_salt", "rx_tomato", "rx_onion")
    hide = await user.post(
        "/v1/recommendations/feedback",
        json={"recipe_id": str(rid("rx_jeera_rice")), "action": "hide", "reason": "not_interested"},
    )
    assert hide.status_code == 201
    skip = await user.post(
        "/v1/recommendations/feedback", json={"recipe_id": str(rid("rx_tomato_rice")), "action": "skip"}
    )
    body = (await user.post("/v1/recommendations", json={"mode": "use_what_we_have"})).json()
    assert body["today"] == []
    assert (await user.post(f"/v1/recommendations/feedback/{hide.json()['id']}/undo")).status_code == 204
    assert (await user.post(f"/v1/recommendations/feedback/{skip.json()['id']}/undo")).status_code == 204
    again = (await user.post("/v1/recommendations", json={"mode": "use_what_we_have"})).json()
    assert {c["slug"] for c in again["today"]} == {"rx_jeera_rice", "rx_tomato_rice"}


async def test_personalization_requires_consent_and_learns_from_saves(new_user, owner_sql) -> None:
    user: User = await new_user()
    hh = await household_of(user)
    await user.post(
        "/v1/recommendations/feedback", json={"recipe_id": str(rid("rx_dal_tadka")), "action": "save"}
    )
    no_consent = await owner_sql("select count(*) from app.taste_profiles where household_id = :h", {"h": hh})
    assert no_consent[0][0] == 0

    await user.put("/v1/me/consents", json={"personalization": True})
    await user.post(
        "/v1/recommendations/feedback", json={"recipe_id": str(rid("rx_dal_tadka")), "action": "save"}
    )
    learned = await owner_sql(
        "select weight from app.taste_profiles where household_id = :h and dimension = 'cuisine' and key = 'indian'",
        {"h": hh},
    )
    assert learned and float(learned[0][0]) > 0
    body = (await user.post("/v1/recommendations", json={})).json()
    assert body["personalized"] is True and body["ranking_mode"] == "personalized"
    saved = (await user.get("/v1/me/saved-recipes")).json()
    assert [s["slug"] for s in saved] == ["rx_dal_tadka"]


async def test_cook_signal_from_outbox_updates_taste_via_worker(new_user, owner_sql) -> None:
    user: User = await new_user()
    hh = await household_of(user)
    await user.put("/v1/me/consents", json={"personalization": True})
    await owner_sql(
        "insert into app.outbox_events (topic, payload, user_id, household_id) values ('cook.confirmed',"
        " jsonb_build_object('actor_id', cast(:u as text), 'household_id', cast(:h as text),"
        " 'recipe_id', cast(:r as text)), cast(:u as uuid), cast(:h as uuid))",
        {"u": str(user.id), "h": hh, "r": str(rid("rx_chicken_bowl"))},
    )
    await drain()
    taste = await owner_sql(
        "select weight from app.taste_profiles where household_id = :h and dimension = 'cuisine' and key = 'american'",
        {"h": hh},
    )
    assert taste and float(taste[0][0]) >= 3.0
    fb = await owner_sql(
        "select action from app.recommendation_feedback where user_id = :u", {"u": str(user.id)}
    )
    assert ("cook",) in [tuple(r) for r in fb]


async def test_t22_recommendation_rate_limit(new_user) -> None:
    user: User = await new_user()
    statuses = [(await user.post("/v1/recommendations", json={})).status_code for _ in range(11)]
    assert statuses[:10] == [200] * 10
    limited = await user.post("/v1/recommendations", json={})
    assert limited.status_code == 429
    assert limited.json()["retryable"] is True and int(limited.headers["retry-after"]) > 0


async def test_t31_only_tier3_published_recipes_are_recommended(new_user, owner_sql) -> None:
    user: User = await new_user()
    await owner_sql("update app.recipes set trust_tier = 2 where id = :r", {"r": rid("rx_jeera_rice")})
    reset_catalog_cache()
    try:
        await stock(owner_sql, await household_of(user), "rx_rice", "rx_salt")
        body = (await user.post("/v1/recommendations", json={})).json()
        assert "rx_jeera_rice" not in recipe_slugs(body)
    finally:
        await owner_sql("update app.recipes set trust_tier = 3 where id = :r", {"r": rid("rx_jeera_rice")})
        reset_catalog_cache()


async def test_stats_job_counts_only_consenting_households(new_user, owner_sql) -> None:
    from cookcircle_api.db import worker_session
    from cookcircle_api.recommendations.jobs import refresh_recipe_stats, refresh_similarity

    consenting: User = await new_user()
    await consenting.put("/v1/me/consents", json={"personalization": True})
    private: User = await new_user()
    for user in (consenting, private):
        await user.post(
            "/v1/recommendations/feedback", json={"recipe_id": str(rid("rx_pb_oats")), "action": "save"}
        )
    async with worker_session() as session:
        await refresh_recipe_stats(session, {})
        await refresh_similarity(session, {})
    stats = await owner_sql(
        "select coalesce(sum(saves), 0) from app.recipe_stats where recipe_id = :r", {"r": rid("rx_pb_oats")}
    )
    # Independent oracle: saves in the last 90 days by users whose latest personalization consent is granted.
    oracle = await owner_sql(
        "select count(*) from app.recommendation_feedback f where f.recipe_id = :r and f.action = 'save'"
        " and f.created_at > now() - interval '90 days' and (select c.granted from app.consent_events c"
        "  where c.user_id = f.user_id and c.purpose = 'personalization' order by c.recorded_at desc limit 1)",
        {"r": rid("rx_pb_oats")},
    )
    assert stats[0][0] == oracle[0][0] >= 1
    private_save = await owner_sql(
        "select count(*) from app.recommendation_feedback where recipe_id = :r and user_id = :u",
        {"r": rid("rx_pb_oats"), "u": str(private.id)},
    )
    assert private_save[0][0] == 1  # recorded for the user, but excluded from the shared aggregate
    neighbours = await owner_sql(
        "select neighbour_id from app.recipe_similarity where recipe_id = :r order by score desc",
        {"r": rid("rx_jeera_rice")},
    )
    assert rid("rx_tomato_rice") in [n[0] for n in neighbours]


async def test_staff_featured_community_recipe_is_recommendable_but_tier2_is_not(new_user, owner_sql) -> None:
    author: User = await new_user()
    reader: User = await new_user()
    for tier, slug in ((3, "rx_featured_rice"), (2, "rx_community_rice")):
        recipe_id = rid(slug)
        await owner_sql(
            "insert into app.recipes (id, slug, owner_type, author_id, status, trust_tier, published_at)"
            " values (:id, :slug, 'user', :a, 'published', :t, now()) on conflict do nothing",
            {"id": recipe_id, "slug": slug, "a": str(author.id), "t": tier},
        )
        version = rid(slug + ":v1")
        await owner_sql(
            "insert into app.recipe_versions (id, recipe_id, version_number, title, cuisine, steps, yield_servings,"
            " time_minutes, review_state, meal_types) values (:v, :r, 1, :t, 'indian', array['Cook'], 2, 15,"
            " 'reviewed', array['dinner']) on conflict do nothing",
            {"v": version, "r": recipe_id, "t": slug},
        )
        await owner_sql(
            "update app.recipes set current_version_id = :v where id = :r", {"v": version, "r": recipe_id}
        )
        await owner_sql(
            "insert into app.recipe_ingredients (recipe_version_id, position, ingredient_id, amount, unit)"
            " select :v, 0, id, 100, 'g' from app.ingredients where slug = 'rx_rice'"
            " and not exists (select 1 from app.recipe_ingredients where recipe_version_id = :v)",
            {"v": version},
        )
    reset_catalog_cache()
    await stock(owner_sql, await household_of(reader), "rx_rice")
    slugs = recipe_slugs((await reader.post("/v1/recommendations", json={"mode": "use_what_we_have"})).json())
    assert "rx_featured_rice" in slugs and "rx_community_rice" not in slugs
