"""Catalog, CNF import, publishing and mapping review on real Postgres.

FR-03, FR-07, FR-09, FR-12; T06, T32, T46, T47, T48, T52. Nutrient values come from the
synthetic CNF fixture in tests/fixtures/cnf/ (not real nutrition data).
"""

from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

from cookcircle_api.catalog import seed_data
from cookcircle_api.catalog.importers import cnf
from cookcircle_api.nutrition.engine import scale_snapshot
from cookcircle_api.nutrition.rounding import value_string
from tests.catalog_helpers import CNF_FIXTURE, unique
from tests.conftest import User

D = Decimal


# ---------------------------------------------------------------- import (T46, T47)


async def test_t46_reimporting_the_same_release_changes_zero_rows(
    database: dict[str, str], owner_sql
) -> None:
    engine = create_async_engine(database["MIGRATION_DATABASE_URL"])
    try:
        async with engine.begin() as conn:
            first = await cnf.import_cnf(conn, CNF_FIXTURE, release="CNF-T46")
        before = await owner_sql(
            "select f.external_id, f.description, f.description_fr, n.nutrient_code, n.value, n.value_basis,"
            " n.xmin::text from app.food_sources f join app.food_nutrients n on n.food_source_id = f.id"
            " where f.data_version = 'CNF-T46' order by 1, 4"
        )
        async with engine.begin() as conn:
            second = await cnf.import_cnf(conn, CNF_FIXTURE, release="CNF-T46")
        after = await owner_sql(
            "select f.external_id, f.description, f.description_fr, n.nutrient_code, n.value, n.value_basis,"
            " n.xmin::text from app.food_sources f join app.food_nutrients n on n.food_source_id = f.id"
            " where f.data_version = 'CNF-T46' order by 1, 4"
        )
    finally:
        await engine.dispose()
    assert first.foods_inserted == 11 and first.nutrients_inserted > 0 and first.staged_inserted > 0
    assert second.changed == 0, second.as_dict()
    assert before == after  # same rows, same transaction ids: nothing was rewritten
    runs = await owner_sql("select count(*) from app.food_import_runs where data_version = 'CNF-T46'")
    assert runs[0][0] == 2


async def test_import_decodes_french_names_and_classifies_state(owner_sql, seeded_catalog) -> None:
    rows = dict(
        await owner_sql(
            "select external_id, description_fr || '|' || food_state from app.food_sources"
            " where data_version = 'CNF-2015' and external_id in ('900005', '900010', '900011')"
        )
    )
    assert rows["900005"] == "Épices, graines de cumin|raw"
    assert rows["900010"].endswith("|cooked")
    assert rows["900011"] == "Soufflé au fromage|raw"


async def test_t47_assumed_zero_is_stored_as_zero_and_missing_stays_absent(
    client: AsyncClient, owner_sql, catalog_ids
) -> None:
    salt = await owner_sql(
        "select n.nutrient_code, n.value, n.value_basis from app.food_nutrients n"
        " join app.food_sources f on f.id = n.food_source_id"
        " where f.data_version = 'CNF-2015' and f.external_id = '900008' order by 1"
    )
    by_code = {r[0]: (r[1], r[2]) for r in salt}
    assert by_code["protein_g"] == (D(0), "assumed_zero")
    assert by_code["sodium_mg"][1] == "measured"
    ghee_fibre = await owner_sql(
        "select count(*) from app.food_nutrients n join app.food_sources f on f.id = n.food_source_id"
        " where f.external_id = '900007' and f.data_version = 'CNF-2015' and n.nutrient_code = 'fibre_g'"
    )
    blank_sugar = await owner_sql(
        "select count(*) from app.food_nutrients n join app.food_sources f on f.id = n.food_source_id"
        " where f.external_id = '900010' and f.data_version = 'CNF-2015' and n.nutrient_code = 'sugars_g'"
    )
    assert ghee_fibre[0][0] == 0 and blank_sugar[0][0] == 0

    salt_id = catalog_ids["foods"]["Salt, table"]
    body = (await client.get(f"/v1/foods/{salt_id}", params={"amount": "6", "unit": "g"})).json()
    assert body["nutrition"]["nutrients"]["protein_g"] == {"value": "0.00", "display": "0"}
    ghee_id = catalog_ids["foods"]["Butter oil, anhydrous"]
    ghee = (await client.get(f"/v1/foods/{ghee_id}")).json()
    assert ghee["nutrition"]["nutrients"]["fibre_g"] is None
    assert "fibre_g" in ghee["nutrition"]["missing"]


# ---------------------------------------------------------------- seed


async def test_seed_ports_every_starter_ingredient_and_recipe(owner_sql, seeded_catalog) -> None:
    assert len(seed_data.INGREDIENTS) == 65 and len(seed_data.RECIPES) == 19
    counts = await owner_sql(
        "select (select count(*) from app.ingredients where slug = any(:s) and review_status = 'reviewed'),"
        " (select count(*) from app.recipes r join app.recipe_versions v on v.id = r.current_version_id"
        "   where r.slug = any(:r) and r.status = 'published' and r.trust_tier = 3 and v.review_state = 'draft')",
        {"s": [i.slug for i in seed_data.INGREDIENTS], "r": [r.slug for r in seed_data.RECIPES]},
    )
    assert counts[0] == (65, 19)
    allergens = await owner_sql(
        "select a.allergen_code, a.status from app.ingredient_allergens a"
        " join app.ingredients i on i.id = a.ingredient_id where i.slug = 'paneer'"
    )
    assert allergens == [("milk", "contains")]
    conv = await owner_sql(
        "select c.factor, c.source from app.unit_conversions c join app.ingredients i on i.id = c.ingredient_id"
        " where i.slug = 'salt' and c.from_unit = 'tsp'"
    )
    assert conv[0][0] == D("6.0000") and "needs nutrition review" in conv[0][1]
    use_soon = await owner_sql(
        "select slug, use_soon_days from app.ingredients where slug in ('spinach', 'salt')"
    )
    assert dict(use_soon) == {"spinach": 4, "salt": None}


async def test_seed_is_idempotent_and_never_auto_reviews_without_flag(
    database, owner_sql, seeded_catalog
) -> None:
    from cookcircle_api.catalog.seed import run_seed

    before = await owner_sql(
        "select (select count(*) from app.ingredients), (select count(*) from app.ingredient_aliases),"
        " (select count(*) from app.recipe_versions), (select count(*) from app.ingredient_food_mappings)"
    )
    report = await run_seed(database["MIGRATION_DATABASE_URL"])
    after = await owner_sql(
        "select (select count(*) from app.ingredients), (select count(*) from app.ingredient_aliases),"
        " (select count(*) from app.recipe_versions), (select count(*) from app.ingredient_food_mappings)"
    )
    assert before == after
    assert report.approved == 0
    dev = await owner_sql(
        "select count(*) from app.ingredient_food_mappings where review_status = 'reviewed' and review_note = 'dev-seed'"
    )
    assert dev[0][0] == 9  # every fixture food that matches a curated term


async def test_seed_refuses_staging_and_production(monkeypatch, database) -> None:

    from cookcircle_api.catalog.seed import SeedRefused, run_seed
    from cookcircle_api.settings import get_settings

    for env in ("staging", "production"):
        monkeypatch.setenv("ENVIRONMENT", env)
        get_settings.cache_clear()
        with pytest.raises(SeedRefused):
            await run_seed(database["MIGRATION_DATABASE_URL"])
    monkeypatch.setenv("ENVIRONMENT", "dev")
    get_settings.cache_clear()
    with pytest.raises(SeedRefused):
        await run_seed(database["MIGRATION_DATABASE_URL"], dev_approve=True)
    monkeypatch.setenv("ENVIRONMENT", "test")
    get_settings.cache_clear()


async def test_seeded_snapshots_complete_partial_and_never_zero(client: AsyncClient) -> None:
    dal = (await client.get("/v1/recipes/dal_tadka")).json()
    assert dal["nutrition"]["status"] == "complete"
    assert dal["nutrition"]["nutrients"]["fibre_g"] is None  # ghee has no fibre value
    assert dal["nutrition"]["nutrients"]["energy_kcal"]["display"].isdigit()
    assert dal["nutrition_attribution"] == "Nutrition data: Canadian Nutrient File (Health Canada)"

    # T06/T32: paneer has no CNF food, so paneer bhurji is partial with null macros, never 0.
    bhurji = (await client.get("/v1/recipes/paneer_bhurji")).json()
    assert bhurji["nutrition"]["status"] == "partial"
    for code in ("energy_kcal", "protein_g", "carb_g", "fat_g"):
        assert bhurji["nutrition"]["nutrients"][code] is None
        assert code in bhurji["nutrition"]["missing"]
    assert any("Paneer" in a for a in bhurji["nutrition"]["assumptions"])


# ---------------------------------------------------------------- public API


async def test_anonymous_sees_published_recipes_with_draft_label_and_source(client: AsyncClient) -> None:
    listed = (await client.get("/v1/recipes")).json()
    slugs = {r["slug"] for r in listed}
    assert {r.slug for r in seed_data.RECIPES} <= slugs
    indian_dinner = (
        await client.get("/v1/recipes", params={"cuisine": "indian", "meal_type": "breakfast"})
    ).json()
    assert {r["slug"] for r in indian_dinner} >= {"egg_bhurji", "paneer_bhurji"}
    assert all(r["cuisine"] == "indian" and "breakfast" in r["meal_types"] for r in indian_dinner)

    dal = (await client.get("/v1/recipes/dal_tadka")).json()
    assert dal["review_state"] == "draft" and dal["review_label"] == "draft, not yet reviewed"
    assert dal["source"] == {
        "owner": "CookCircle",
        "attribution": "CookCircle test kitchen",
        "license_type": "owned",
        "source_url": None,
    }
    assert dal["steps"] and dal["categories"] == ["dal"]


async def test_recipe_scaling_is_deterministic_and_nutrition_scales_t48(client: AsyncClient) -> None:
    base = (await client.get("/v1/recipes/dal_tadka")).json()
    doubled = (await client.get("/v1/recipes/dal_tadka", params={"servings": 8})).json()
    amounts = {i["slug"]: i["amount"] for i in doubled["ingredients"]}
    assert amounts["toor_dal"] == "400" and amounts["onion"] == "2" and amounts["turmeric"] == "1"
    assert doubled["scale"] == "2"
    six = (await client.get("/v1/recipes/dal_tadka", params={"servings": 6})).json()
    assert {i["slug"]: i["amount"] for i in six["ingredients"]}["onion"] == "1.5"
    # Per-serving nutrition never changes with yield scaling.
    assert doubled["nutrition"] == base["nutrition"]

    portion = (await client.get("/v1/recipes/dal_tadka", params={"servings": "1.5"})).json()
    expected = scale_snapshot(base["nutrition"], D("1.5"))
    assert portion["nutrition_for_servings"]["nutrients"] == expected["nutrients"]
    kcal = D(base["nutrition"]["nutrients"]["energy_kcal"]["value"])
    assert portion["nutrition_for_servings"]["nutrients"]["energy_kcal"]["value"] == value_string(
        kcal * D("1.5")
    )


async def test_ingredient_typeahead_aliases_and_prefix_ranking(client: AsyncClient, seeded_catalog) -> None:
    jeera = (await client.get("/v1/ingredients", params={"q": "jeera"})).json()
    assert jeera[0]["slug"] == "cumin" and jeera[0]["matched_alias"] == "jeera"
    assert (await client.get("/v1/ingredients", params={"q": "JEERA "})).json()[0]["slug"] == "cumin"
    haldi = (await client.get("/v1/ingredients", params={"q": "hal"})).json()
    assert haldi[0]["slug"] == "turmeric"

    chi = [i["slug"] for i in (await client.get("/v1/ingredients", params={"q": "chi"})).json()]
    assert {"chicken", "chickpeas"} <= set(chi[:4])  # name and alias prefixes first
    assert chi.index("green_chili") > max(chi.index("chicken"), chi.index("chickpeas"))  # word prefix later

    fuzzy = [i["slug"] for i in (await client.get("/v1/ingredients", params={"q": "tumeric"})).json()]
    assert "turmeric" in fuzzy  # trigram match on a typo

    spices = (await client.get("/v1/ingredients", params={"category": "spices"})).json()
    assert {i["category"] for i in spices} == {"spices"}
    assert {i.slug for i in seed_data.INGREDIENTS if i.category == "spices"} <= {i["slug"] for i in spices}
    canadian = (await client.get("/v1/ingredients", params={"q": "rice", "cuisine": "canadian"})).json()
    assert all("canadian" in i["cuisines"] for i in canadian)


async def test_ingredient_detail_shows_conversions_and_mapped_food(client: AsyncClient, catalog_ids) -> None:
    onion = (await client.get(f"/v1/ingredients/{catalog_ids['ingredients']['onion']}")).json()
    assert onion["aliases"] == ["kanda", "pyaz"]
    assert onion["conversions"][0]["unit"] == "pcs" and onion["conversions"][0]["grams"] == "150"
    assert onion["nutrition_food"]["description"] == "Onion, raw"
    assert onion["nutrition_food"]["provider"] == "CNF"


async def test_food_search_and_amounts(client: AsyncClient) -> None:
    hits = (await client.get("/v1/foods/search", params={"q": "onion"})).json()
    assert hits[0]["description"] == "Onion, raw"
    assert hits[0]["source_label"] == "Canadian Nutrient File (Health Canada), 2015"
    assert hits[0]["ingredient_name"] == "Onion"
    by_alias = (await client.get("/v1/foods/search", params={"q": "jeera"})).json()
    assert [h["description"] for h in by_alias] == ["Spices, cumin seed"]
    # Unreviewed or unmapped foods are not offered for quick logging.
    assert (await client.get("/v1/foods/search", params={"q": "souffle"})).json() == []

    food_id = hits[0]["id"]
    one = (await client.get(f"/v1/foods/{food_id}", params={"amount": 1, "unit": "pcs"})).json()
    assert one["nutrition"]["grams"] == "135.00"  # 150 g x 0.90 edible
    assert one["nutrition"]["nutrients"]["energy_kcal"]["value"] == "54.00"  # synthetic 40 kcal/100 g
    no_conv = await client.get(f"/v1/foods/{food_id}", params={"amount": 1, "unit": "cup"})
    assert no_conv.status_code == 422 and no_conv.json()["code"] == "no_conversion"


# ---------------------------------------------------------------- staff access


async def test_admin_endpoints_require_staff_role_and_mfa(new_user, staff) -> None:
    member: User = await new_user()
    assert (await member.get("/v1/admin/mappings")).status_code == 403
    editor_aal1 = await staff("editor", aal="aal1")
    denied = await editor_aal1.post("/v1/admin/recipes", json={})
    assert denied.status_code in (403, 422)
    assert (await editor_aal1.get(f"/v1/admin/recipes/{member.id}")).json()["code"] == "mfa_required"
    editor = await staff("editor")
    # Role separation: an editor is not a nutrition reviewer.
    assert (await editor.get("/v1/admin/mappings")).status_code == 403
    reviewer = await staff("nutrition_reviewer")
    assert (await reviewer.get("/v1/admin/mappings")).status_code == 200
    assert (
        await reviewer.post(
            "/v1/admin/recipes/00000000-0000-0000-0000-000000000000/withdraw", json={"reason": "x" * 5}
        )
    ).status_code == 403
    assert (
        await member.patch("/v1/admin/ingredients/00000000-0000-0000-0000-000000000000", json={})
    ).status_code == 403


# ---------------------------------------------------------------- publishing


def _version(
    title: str, ings: dict[str, Any], rights: Any, lines: list[tuple[str, str | None, str]]
) -> dict[str, Any]:
    return {
        "title": title,
        "cuisine": "indian",
        "meal_types": ["dinner"],
        "categories": ["dal"],
        "steps": ["Cook everything together."],
        "yield_servings": 2,
        "time_minutes": 20,
        "rights_id": str(rights),
        "ingredients": [
            {"ingredient_id": str(ings[slug]), "amount": amount, "unit": unit} for slug, amount, unit in lines
        ],
    }


async def test_publish_gate_review_rights_and_mapping_coverage(
    client: AsyncClient, staff, catalog_ids, owner_sql
) -> None:
    editor = await staff("editor")
    ings, rights = catalog_ids["ingredients"], catalog_ids["rights"]
    slug = unique("gate-dal")
    created = await editor.post(
        "/v1/admin/recipes",
        json={
            "slug": slug,
            "version": _version(
                "Gate Dal",
                ings,
                rights,
                [("toor_dal", "100", "g"), ("onion", "1", "pcs"), ("salt", "1", "tsp")],
            ),
        },
    )
    assert created.status_code == 201, created.text
    recipe = created.json()
    vid = recipe["versions"][0]["id"]

    # Drafts are invisible to anyone but staff.
    assert (await client.get(f"/v1/recipes/{slug}")).status_code == 404
    assert slug not in {r["slug"] for r in (await client.get("/v1/recipes")).json()}

    blocked = await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    assert blocked.status_code == 409 and "version_not_reviewed" in blocked.json()["blockers"]

    reviewed = await editor.post(f"/v1/admin/recipe-versions/{vid}/review", json={"decision": "reviewed"})
    assert reviewed.status_code == 200 and reviewed.json()["review_state"] == "reviewed"
    published = await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"

    public = (await client.get(f"/v1/recipes/{slug}")).json()
    assert public["review_label"] == "reviewed" and public["nutrition"]["status"] == "complete"
    audits = await owner_sql(
        "select action from app.audit_events where resource_id = :r order by created_at", {"r": recipe["id"]}
    )
    assert [a[0] for a in audits] == ["recipe.create", "recipe.publish"]

    # Published versions are immutable.
    again = await editor.post(f"/v1/admin/recipe-versions/{vid}/review", json={"decision": "rejected"})
    assert again.status_code == 409


async def test_publish_blocks_unmapped_unless_explicitly_partial(
    client: AsyncClient, staff, catalog_ids
) -> None:
    editor = await staff("editor")
    ings, rights = catalog_ids["ingredients"], catalog_ids["rights"]
    slug = unique("gate-paneer")
    recipe = (
        await editor.post(
            "/v1/admin/recipes",
            json={
                "slug": slug,
                "version": _version(
                    "Gate Paneer", ings, rights, [("paneer", "200", "g"), ("onion", "1", "pcs")]
                ),
            },
        )
    ).json()
    vid = recipe["versions"][0]["id"]
    await editor.post(f"/v1/admin/recipe-versions/{vid}/review", json={"decision": "reviewed"})
    check = (await editor.get(f"/v1/admin/recipe-versions/{vid}/publish-check")).json()
    assert check["ready"] is False and check["unmapped_ingredients"] == ["paneer"]

    blocked = await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    assert blocked.status_code == 409
    assert blocked.json()["blockers"] == ["nutrition_incomplete"]
    assert blocked.json()["unmapped_ingredients"] == ["paneer"]

    partial = await editor.post(
        f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid, "allow_partial_nutrition": True}
    )
    assert partial.status_code == 200
    shown = (await client.get(f"/v1/recipes/{slug}")).json()["nutrition"]
    assert shown["status"] == "partial" and "energy_kcal" in shown["missing"]
    assert shown["nutrients"]["energy_kcal"] is None


async def test_publish_blocks_without_display_rights(staff, catalog_ids, owner_sql) -> None:
    editor = await staff("editor")
    rights = (
        await owner_sql(
            "insert into app.content_rights (owner, license_type, display_allowed) values ('Someone', 'licensed', false)"
            " returning id"
        )
    )[0][0]
    recipe = (
        await editor.post(
            "/v1/admin/recipes",
            json={
                "slug": unique("no-rights"),
                "version": _version("No Rights", catalog_ids["ingredients"], rights, [("salt", "1", "tsp")]),
            },
        )
    ).json()
    vid = recipe["versions"][0]["id"]
    await editor.post(f"/v1/admin/recipe-versions/{vid}/review", json={"decision": "reviewed"})
    blocked = await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    assert blocked.status_code == 409 and "rights_display_not_allowed" in blocked.json()["blockers"]


async def test_withdraw_hides_recipe_and_emits_outbox_event(
    client: AsyncClient, staff, catalog_ids, owner_sql
) -> None:
    editor = await staff("editor")
    slug = unique("withdraw-me")
    recipe = (
        await editor.post(
            "/v1/admin/recipes",
            json={
                "slug": slug,
                "version": _version(
                    "Withdraw Me", catalog_ids["ingredients"], catalog_ids["rights"], [("salt", "1", "tsp")]
                ),
            },
        )
    ).json()
    vid = recipe["versions"][0]["id"]
    await editor.post(f"/v1/admin/recipe-versions/{vid}/review", json={"decision": "reviewed"})
    assert (
        await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    ).status_code == 200
    key = {"Idempotency-Key": unique("withdraw")}
    first = await editor.post(
        f"/v1/admin/recipes/{recipe['id']}/withdraw", json={"reason": "unsafe step"}, headers=key
    )
    replay = await editor.post(
        f"/v1/admin/recipes/{recipe['id']}/withdraw", json={"reason": "unsafe step"}, headers=key
    )
    assert first.status_code == replay.status_code == 200 and first.json() == replay.json()
    assert first.json()["status"] == "withdrawn"
    assert (await client.get(f"/v1/recipes/{slug}")).status_code == 410
    assert slug not in {r["slug"] for r in (await client.get("/v1/recipes")).json()}
    events = await owner_sql(
        "select count(*) from app.outbox_events where topic = 'recipe.withdrawn' and payload->>'recipe_id' = :r",
        {"r": recipe["id"]},
    )
    assert events[0][0] == 1


# ---------------------------------------------------------------- mapping review (T52)


async def test_t52_repointing_a_mapping_never_changes_existing_snapshots(
    client: AsyncClient, staff, catalog_ids, owner_sql
) -> None:
    editor = await staff("editor")
    reviewer = await staff("nutrition_reviewer")
    foods = catalog_ids["foods"]
    slug = unique("t52_garlic")
    ing = await editor.post(
        "/v1/admin/ingredients",
        json={
            "slug": slug,
            "name": f"Test garlic {slug}",
            "category": "produce",
            "default_unit": "g",
            "review_status": "reviewed",
        },
    )
    assert ing.status_code == 201, ing.text
    ing_id = ing.json()["id"]

    proposed = await reviewer.post(
        "/v1/admin/mappings", json={"ingredient_id": ing_id, "food_source_id": str(foods["Garlic, raw"])}
    )
    assert proposed.status_code == 201 and proposed.json()["review_status"] == "proposed"
    mapping_id = proposed.json()["id"]
    queue = (await reviewer.get("/v1/admin/mappings", params={"ingredient_id": ing_id})).json()
    assert [m["id"] for m in queue] == [mapping_id]
    approved = await reviewer.post(f"/v1/admin/mappings/{mapping_id}/approve", json={"note": "matches"})
    assert approved.json()["review_status"] == "reviewed"

    recipe = (
        await editor.post(
            "/v1/admin/recipes",
            json={
                "slug": unique("t52-recipe"),
                "version": _version("T52", {slug: ing_id}, catalog_ids["rights"], [(slug, "100", "g")]),
            },
        )
    ).json()
    vid = recipe["versions"][0]["id"]
    await editor.post(f"/v1/admin/recipe-versions/{vid}/review", json={"decision": "reviewed"})
    await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    before = (await client.get(f"/v1/recipes/{recipe['id']}")).json()["nutrition"]
    assert before["nutrients"]["energy_kcal"]["value"] == "75.00"  # 100 g x 150 kcal / 2 servings
    dal_before = (await client.get("/v1/recipes/dal_tadka")).json()["nutrition"]

    # A cooked food can't replace a raw mapping.
    mismatch = await reviewer.post(
        f"/v1/admin/mappings/{mapping_id}/repoint",
        json={"food_source_id": str(foods["Peas, split, boiled"]), "note": "wrong state"},
    )
    assert mismatch.status_code == 422 and mismatch.json()["code"] == "food_state_mismatch"

    repointed = await reviewer.post(
        f"/v1/admin/mappings/{mapping_id}/repoint",
        json={"food_source_id": str(foods["Cheese souffle"]), "note": "re-point for test"},
    )
    assert repointed.status_code == 200, repointed.text
    assert repointed.json()["supersedes_id"] == mapping_id
    old = await owner_sql(
        "select review_status, food_source_id from app.ingredient_food_mappings where id = :m",
        {"m": mapping_id},
    )
    assert old[0] == ("superseded", foods["Garlic, raw"])  # the old row keeps its food

    after = (await client.get(f"/v1/recipes/{recipe['id']}")).json()["nutrition"]
    assert after == before
    assert (await client.get("/v1/recipes/dal_tadka")).json()["nutrition"] == dal_before
    # Re-publishing the same version keeps its frozen snapshot.
    await editor.post(f"/v1/admin/recipes/{recipe['id']}/publish", json={"version_id": vid})
    assert (await client.get(f"/v1/recipes/{recipe['id']}")).json()["nutrition"] == before
    # A new computation (e.g. a new version) would use the new mapping: 100 g x 200 kcal / 2.
    check = (await editor.get(f"/v1/admin/recipe-versions/{vid}/publish-check")).json()
    assert check["nutrition"] == before  # published versions report their frozen snapshot
    audits = await owner_sql(
        "select action from app.audit_events where resource_type = 'ingredient_food_mapping'"
        " and delta->>'ingredient_id' = :i order by created_at",
        {"i": ing_id},
    )
    assert [a[0] for a in audits] == ["mapping.propose", "mapping.approve", "mapping.repoint"]

    new_version = await editor.post(
        f"/v1/admin/recipes/{recipe['id']}/versions",
        json=_version("T52 v2", {slug: ing_id}, catalog_ids["rights"], [(slug, "100", "g")]),
    )
    v2 = new_version.json()["versions"][1]["id"]
    fresh = (await editor.get(f"/v1/admin/recipe-versions/{v2}/publish-check")).json()
    assert fresh["nutrition"]["nutrients"]["energy_kcal"]["value"] == "100.00"


async def test_approving_a_second_mapping_supersedes_the_first(staff, catalog_ids, owner_sql) -> None:
    editor = await staff("editor")
    reviewer = await staff("nutrition_reviewer")
    foods = catalog_ids["foods"]
    slug = unique("supersede")
    ing_id = (
        await editor.post(
            "/v1/admin/ingredients",
            json={
                "slug": slug,
                "name": slug,
                "category": "pulses",
                "default_unit": "g",
                "aliases": [f"alias {slug}"],
            },
        )
    ).json()["id"]
    first = (
        await reviewer.post(
            "/v1/admin/mappings", json={"ingredient_id": ing_id, "food_source_id": str(foods["Onion, raw"])}
        )
    ).json()
    await reviewer.post(f"/v1/admin/mappings/{first['id']}/approve", json={})
    second = (
        await reviewer.post(
            "/v1/admin/mappings", json={"ingredient_id": ing_id, "food_source_id": str(foods["Garlic, raw"])}
        )
    ).json()
    approved = (await reviewer.post(f"/v1/admin/mappings/{second['id']}/approve", json={})).json()
    assert approved["supersedes_id"] == first["id"]
    statuses = dict(
        await owner_sql(
            "select id::text, review_status from app.ingredient_food_mappings where ingredient_id = :i",
            {"i": ing_id},
        )
    )
    assert statuses == {first["id"]: "superseded", second["id"]: "reviewed"}
    rejected = (
        await reviewer.post(
            "/v1/admin/mappings", json={"ingredient_id": ing_id, "food_source_id": str(foods["Salt, table"])}
        )
    ).json()
    out = await reviewer.post(f"/v1/admin/mappings/{rejected['id']}/reject", json={"note": "not salt"})
    assert out.json()["review_status"] == "rejected"


async def test_editor_manages_ingredients_aliases_and_allergens(client: AsyncClient, staff) -> None:
    editor = await staff("editor")
    slug = unique("hing")
    created = await editor.post(
        "/v1/admin/ingredients",
        json={
            "slug": slug,
            "name": "Asafoetida",
            "category": "spices",
            "default_unit": "tsp",
            "aliases": [f"hing {slug}"],
            "allergens": {"wheat": "may_contain"},
        },
    )
    assert created.status_code == 201, created.text
    ing = created.json()
    assert ing["allergens"] == [{"code": "wheat", "status": "may_contain"}]
    # Draft ingredients are hidden from the public typeahead (RLS) until reviewed.
    assert (await client.get(f"/v1/ingredients/{ing['id']}")).status_code == 404
    dup = await editor.post(f"/v1/admin/ingredients/{ing['id']}/aliases", json={"alias": "jeera"})
    assert dup.status_code == 409 and dup.json()["code"] == "alias_taken"
    alias = await editor.post(f"/v1/admin/ingredients/{ing['id']}/aliases", json={"alias": f"Heeng {slug}"})
    assert alias.status_code == 201
    set_allergen = await editor.put(
        f"/v1/admin/ingredients/{ing['id']}/allergens/wheat", json={"status": "contains"}
    )
    assert set_allergen.json()["allergens"] == [{"code": "wheat", "status": "contains"}]
    patched = await editor.patch(f"/v1/admin/ingredients/{ing['id']}", json={"review_status": "reviewed"})
    assert patched.status_code == 200
    found = (await client.get("/v1/ingredients", params={"q": f"heeng {slug}"})).json()
    assert found[0]["id"] == ing["id"] and found[0]["matched_alias"] == f"Heeng {slug}"
    removed = await editor.delete(f"/v1/admin/ingredients/{ing['id']}/aliases/{alias.json()['id']}")
    assert removed.status_code == 204
