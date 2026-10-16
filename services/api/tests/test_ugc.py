"""User recipes, trust tiers, parsing and remixes: T31, T32 (E13-T01, E13-T02; gap 10, gap 11)."""

from decimal import Decimal
from typing import Any

import pytest

from cookcircle_api.recommendations.data import reset_catalog_cache
from cookcircle_api.ugc.parser import score, split_line
from cookcircle_api.worker import drain
from tests.conftest import User
from tests.kitchen import make_catalog
from tests.social_helpers import follow, member, public_recipe, random_steps, set_switches


@pytest.fixture(autouse=True)
async def community(owner_sql: Any, client: Any) -> Any:
    await set_switches(owner_sql, True)
    yield
    await set_switches(owner_sql, False)


def recipe(lines: list[str], steps: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "title": "Test bowl",
        "steps": random_steps() if steps is None else steps,
        "yield_servings": 2,
        "time_minutes": 25,
        "ingredient_lines": lines,
        **extra,
    }


def test_line_grammar_quantities_units_and_notes() -> None:
    line = split_line("1 1/2 cups Chickpeas, drained and rinsed")
    assert line.amount == Decimal("1.500") and line.unit == "cup" and line.name == "chickpeas"
    assert line.preparation_note == "drained and rinsed"
    assert split_line("200g paneer").amount == Decimal("200.000")
    assert split_line("1 kg rice").amount == Decimal("1000.000") and split_line("1 kg rice").unit == "g"
    assert split_line("½ tsp salt").amount == Decimal("0.500")
    assert split_line("2 onions").unit == "pcs"
    salt = split_line("salt to taste")
    assert salt.amount is None and salt.name == "salt" and salt.preparation_note == "to taste"
    assert score("red onion", ["Onion"]) == Decimal("0.80")
    assert score("onions", ["Onion"]) == Decimal("0.90")
    assert score("jeera", ["Cumin", "jeera"]) == Decimal("0.95")
    assert score("spin", ["Spinach"]) < Decimal("0.80")


async def test_parse_preview_flags_low_confidence_and_unmapped_lines(new_user, owner_sql) -> None:
    await make_catalog(owner_sql)
    user: User = await new_user()
    response = await user.post(
        "/v1/ugc/ingredient-lines/parse",
        json={"lines": ["200 g spinach", "a handful of zzqx unknownleaf", "1 cup spinac"]},
    )
    assert response.status_code == 200, response.text
    exact, unknown, fuzzy = response.json()
    assert exact["status"] == "auto" and exact["confidence"] == "0.95" and exact["amount"] == "200"
    assert exact["ingredient"]["name"].lower() == "spinach" and exact["needs_confirmation"] is False
    assert unknown["status"] == "unmapped" and unknown["ingredient"] is None and unknown["needs_confirmation"]
    assert fuzzy["status"] in ("needs_confirmation", "unmapped") and fuzzy["needs_confirmation"] is True


async def complete_ingredient(owner_sql: Any) -> str:
    """A seeded, reviewed ingredient whose raw mapping supplies all four core macros."""
    rows = await owner_sql(
        "select i.canonical_name from app.ingredients i"
        " join app.ingredient_food_mappings m on m.ingredient_id = i.id and m.review_status = 'reviewed'"
        "   and m.food_state = 'raw'"
        " where i.review_status = 'reviewed' and i.slug not like 'rx\\_%'"
        " and lower(i.canonical_name) not in ('spinach', 'chickpeas', 'salt')"
        " and (select count(*) from app.food_nutrients n where n.food_source_id = m.food_source_id"
        "   and n.nutrient_code in ('energy_kcal','protein_g','carb_g','fat_g') and n.value is not null) = 4"
        " and (select count(*) from app.ingredients j where lower(j.canonical_name) = lower(i.canonical_name)) = 1"
        " order by i.canonical_name limit 1"
    )
    return str(rows[0][0])


async def test_t32_unmapped_ingredient_means_nutrition_incomplete_and_no_macros(
    new_user, owner_sql, seeded_catalog
) -> None:
    name = await complete_ingredient(owner_sql)
    author, author_h = await member(new_user)
    viewer, _ = await member(new_user)
    await follow(viewer, author_h)
    created = await author.post("/v1/ugc/recipes", json=recipe([f"150 g {name}", "1 zzqx mystery root"]))
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["trust_tier"] == 0 and body["visibility_label"] == "Private to your household"
    assert body["nutrition"] == {
        "status": "incomplete",
        "label": "Nutrition incomplete",
        "energy_kcal": None,
        "protein_g": None,
        "carb_g": None,
        "fat_g": None,
    }
    assert [line["status"] for line in body["ingredient_lines"]] == ["auto", "unmapped"]
    rid = body["id"]
    assert (await author.put(f"/v1/ugc/recipes/{rid}/tier", json={"tier": 1})).status_code == 200
    seen = (await viewer.get(f"/v1/ugc/recipes/{rid}")).json()
    assert seen["nutrition"]["status"] == "incomplete" and seen["nutrition"]["energy_kcal"] is None
    snapshot = await owner_sql(
        "select v.nutrition_snapshot from app.recipes r join app.recipe_versions v on v.id = r.current_version_id"
        " where r.id = :r",
        {"r": rid},
    )
    assert snapshot[0][0] is None  # nothing downstream (cooks, posts) can copy partial macros

    # Editing to drop the unmapped line makes the estimate complete, with the community label.
    updated = await author.put(f"/v1/ugc/recipes/{rid}", json=recipe([f"150 g {name}"]))
    nutrition = updated.json()["nutrition"]
    assert nutrition["status"] == "complete" and nutrition["label"] == "Community estimate, unreviewed"
    assert nutrition["energy_kcal"] is not None
    versions = await owner_sql("select count(*) from app.recipe_versions where recipe_id = :r", {"r": rid})
    assert versions[0][0] == 2  # edits never rewrite the version cooks point at


async def test_confirming_a_low_confidence_line_maps_it(new_user, owner_sql) -> None:
    cat = await make_catalog(owner_sql)
    author: User = await new_user()
    body = (await author.post("/v1/ugc/recipes", json=recipe(["1 cup zzqx greens"]))).json()
    line = body["ingredient_lines"][0]
    assert line["needs_confirmation"] is True
    confirmed = await author.post(
        f"/v1/ugc/recipes/{body['id']}/lines/{line['id']}/confirm",
        json={"ingredient_id": cat.spinach, "amount": "150", "unit": "g"},
    )
    assert confirmed.status_code == 200, confirmed.text
    out = confirmed.json()["ingredient_lines"][0]
    assert out["status"] == "confirmed" and out["confidence"] == "1" and out["amount"] == "150"
    rows = await owner_sql(
        "select ingredient_id from app.recipe_ingredients ri join app.recipes r on r.current_version_id ="
        " ri.recipe_version_id where r.id = :r",
        {"r": body["id"]},
    )
    assert str(rows[0][0]) == cat.spinach


async def test_tiers_visibility_and_checks(new_user, owner_sql, staff) -> None:
    await make_catalog(owner_sql)
    author, author_h = await member(new_user)
    follower, _ = await member(new_user)
    stranger, _ = await member(new_user)
    await follow(follower, author_h)
    rid = (await author.post("/v1/ugc/recipes", json=recipe(["200 g spinach"]))).json()["id"]
    assert (await stranger.get(f"/v1/ugc/recipes/{rid}")).status_code == 404  # Tier 0: household only
    assert (await author.put(f"/v1/ugc/recipes/{rid}/tier", json={"tier": 3})).status_code == 403
    assert (await author.put(f"/v1/ugc/recipes/{rid}/tier", json={"tier": 1})).status_code == 200
    assert (await follower.get(f"/v1/ugc/recipes/{rid}")).status_code == 200
    assert (await stranger.get(f"/v1/ugc/recipes/{rid}")).status_code == 404
    # Even writing the column directly through the API role cannot reach Tier 3 (trigger).
    from sqlalchemy import text

    from cookcircle_api.db import scoped_session

    with pytest.raises(Exception, match="staff review"):
        async with scoped_session(author.id) as session:
            await session.execute(text("update app.recipes set trust_tier = 3 where id = :r"), {"r": rid})

    no_steps = (await author.post("/v1/ugc/recipes", json=recipe(["200 g spinach"], steps=[]))).json()["id"]
    blocked = await author.put(f"/v1/ugc/recipes/{no_steps}/tier", json={"tier": 2})
    assert blocked.status_code == 422 and blocked.json()["failed"] == ["needs_a_step"]
    unmapped = (await author.post("/v1/ugc/recipes", json=recipe(["3 zzqx things"]))).json()["id"]
    blocked = await author.put(f"/v1/ugc/recipes/{unmapped}/tier", json={"tier": 2})
    assert blocked.json()["failed"] == ["needs_a_mapped_ingredient"]

    pending = await author.put(f"/v1/ugc/recipes/{rid}/tier", json={"tier": 2})
    assert pending.status_code == 200 and pending.json()["checks"]["status"] == "pending"
    assert pending.json()["trust_tier"] == 1  # unchanged until the worker's checks pass
    await drain()
    assert (await stranger.get(f"/v1/ugc/recipes/{rid}")).json()["trust_tier"] == 2
    # Tier 3 only through staff review, with rights confirmed and complete nutrition.
    moderator: User = await staff("trust_safety")
    featured = await moderator.post(
        f"/v1/admin/moderation/recipes/{rid}/feature", json={"rights_confirmed": True}
    )
    assert featured.status_code == 409 and "nutrition_incomplete" in featured.json()["blockers"]


async def test_near_duplicate_goes_to_review_not_a_block(new_user, owner_sql, staff) -> None:
    original_author, _ = await member(new_user)
    source = await public_recipe(owner_sql, original_author)
    steps = (await original_author.get(f"/v1/ugc/recipes/{source}")).json()["steps"]
    copier, _ = await member(new_user)
    copy = (await copier.post("/v1/ugc/recipes", json=recipe(["200 g spinach"], steps=steps))).json()["id"]
    await copier.put(f"/v1/ugc/recipes/{copy}/tier", json={"tier": 2})
    await drain()
    mine = (await copier.get(f"/v1/ugc/recipes/{copy}")).json()
    assert mine["checks"]["status"] == "in_review" and mine["trust_tier"] == 0
    case = await owner_sql(
        "select id, source, evidence->>'near_duplicate_of' from app.moderation_cases where target_id = :t",
        {"t": copy},
    )
    assert case[0][1] == "duplicate_check" and case[0][2] == source
    score_row = await owner_sql(
        "select near_duplicate_score from app.ugc_recipe_state where recipe_id = :r", {"r": copy}
    )
    assert score_row[0][0] >= Decimal("0.8")
    moderator: User = await staff("trust_safety")
    dismissed = await moderator.post(
        f"/v1/admin/moderation/cases/{case[0][0]}/actions",
        json={"action": "dismiss", "note": "family recipe"},
    )
    assert dismissed.status_code == 200
    assert (await copier.get(f"/v1/ugc/recipes/{copy}")).json()["trust_tier"] == 2


async def test_remix_keeps_attribution_until_the_original_is_removed(new_user, owner_sql) -> None:
    author, author_h = await member(new_user)
    source = await public_recipe(owner_sql, author)
    fan, _ = await member(new_user)
    remix = await fan.post(f"/v1/ugc/recipes/{source}/remix")
    assert remix.status_code == 201, remix.text
    body = remix.json()
    assert body["trust_tier"] == 0 and body["remixed_from"]["removed"] is False
    assert (
        body["remixed_from"]["recipe_id"] == source and body["remixed_from"]["author"]["handle"] == author_h
    )
    assert (await author.delete(f"/v1/ugc/recipes/{source}")).status_code == 204
    after = (await fan.get(f"/v1/ugc/recipes/{body['id']}")).json()["remixed_from"]
    assert after == {
        "removed": True,
        "label": "Original recipe removed",
        "recipe_id": None,
        "title": None,
        "author": None,
    }
    # Catalog recipes are licensed content and can't be remixed.
    cat = await make_catalog(owner_sql)
    refused = await fan.post(f"/v1/ugc/recipes/{cat.recipe_id}/remix")
    assert refused.status_code == 422 and refused.json()["code"] == "remix_not_allowed"


async def test_t31_community_recipes_never_reach_recommendations(new_user, owner_sql) -> None:
    from tests.rec_fixtures import seed_rec_catalog

    await seed_rec_catalog(owner_sql)
    reset_catalog_cache()
    author, _ = await member(new_user)
    created = (
        await author.post(
            "/v1/ugc/recipes",
            json=recipe(
                ["300 g rice", "5 g salt"], title="Household rice zz", meal_types=["dinner", "lunch"]
            ),
        )
    ).json()
    hid = (await author.get("/v1/household")).json()["id"]
    for line in created["ingredient_lines"]:
        await owner_sql(
            "insert into app.pantry_lots (household_id, ingredient_id, quantity, unit, presence_state)"
            " values (:h, :i, 5000, 'g', 'present')",
            {"h": hid, "i": line["ingredient"]["id"]},
        )
    slug = (await owner_sql("select slug from app.recipes where id = :r", {"r": created["id"]}))[0][0]

    def slugs(body: dict[str, Any]) -> set[str]:
        out = {c["slug"] for c in body["today"]}
        for row in body["rows"]:
            out |= {c["slug"] for c in row["items"]}
        return out

    tier0 = (await author.post("/v1/recommendations", json={"mode": "use_what_we_have"})).json()
    assert slug in slugs(tier0)  # Tier 0: the household's own recipe is a candidate for that household
    await author.put(f"/v1/ugc/recipes/{created['id']}/tier", json={"tier": 2})
    await drain()
    assert (await owner_sql("select trust_tier from app.recipes where id = :r", {"r": created["id"]}))[0][
        0
    ] == 2
    reset_catalog_cache()
    other: User = await new_user()
    for who in (author, other):
        await owner_sql(
            "delete from app.rate_limit_counters where key like :k", {"k": f"recommendations:{who.id}%"}
        )
        body = (await who.post("/v1/recommendations", json={"mode": "allow_missing"})).json()
        assert slug not in slugs(body)
