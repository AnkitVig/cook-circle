"""Small published catalog for recommendation tests (synthetic, owner-inserted)."""

import uuid
from typing import Any

NS = uuid.UUID("6f1f0d2e-6a43-4c8e-9a35-1f7f0c2b6d10")


def iid(slug: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"ing:{slug}")


def rid(slug: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"recipe:{slug}")


INGREDIENTS = [
    # slug, category, tags, allergens, staple
    ("rx_paneer", "dairy_eggs", ["dairy"], {"milk": "contains"}, False),
    ("rx_spinach", "produce", [], {}, False),
    ("rx_onion", "produce", ["root_veg"], {}, False),
    ("rx_tomato", "produce", [], {}, False),
    ("rx_dal", "pulses", [], {}, False),
    ("rx_rice", "grains", [], {}, False),
    ("rx_chicken", "protein", ["poultry"], {}, False),
    ("rx_peanut_butter", "pantry", [], {"peanut": "contains"}, False),
    ("rx_oats", "grains", [], {}, False),
    ("rx_salt", "staples", [], {}, True),
]

RECIPES: list[dict[str, Any]] = [
    {
        "slug": "rx_palak_paneer",
        "cuisine": "indian",
        "meal": ["dinner"],
        "cat": ["curry"],
        "minutes": 35,
        "ings": ["rx_paneer", "rx_spinach", "rx_onion", "rx_salt"],
    },
    {
        "slug": "rx_dal_tadka",
        "cuisine": "indian",
        "meal": ["dinner", "lunch"],
        "cat": ["dal"],
        "minutes": 40,
        "ings": ["rx_dal", "rx_onion", "rx_tomato", "rx_salt"],
    },
    {
        "slug": "rx_jeera_rice",
        "cuisine": "indian",
        "meal": ["dinner", "lunch"],
        "cat": ["rice"],
        "minutes": 20,
        "ings": ["rx_rice", "rx_salt"],
    },
    {
        "slug": "rx_chicken_bowl",
        "cuisine": "american",
        "meal": ["dinner", "lunch"],
        "cat": ["bowl"],
        "minutes": 30,
        "ings": ["rx_chicken", "rx_rice", "rx_tomato", "rx_salt"],
    },
    {
        "slug": "rx_pb_oats",
        "cuisine": "american",
        "meal": ["breakfast"],
        "cat": ["breakfast"],
        "minutes": 10,
        "ings": ["rx_oats", "rx_peanut_butter"],
    },
    {
        "slug": "rx_tomato_rice",
        "cuisine": "canadian",
        "meal": ["dinner"],
        "cat": ["rice"],
        "minutes": 25,
        "ings": ["rx_rice", "rx_tomato", "rx_onion", "rx_salt"],
    },
]


async def seed_rec_catalog(owner_sql) -> None:
    for slug, category, tags, allergens, staple in INGREDIENTS:
        await owner_sql(
            "insert into app.ingredients (id, slug, canonical_name, category, default_unit, is_staple, diet_tags,"
            " review_status, cuisines) values (:id, :slug, :name, :cat, 'g', :staple, :tags, 'reviewed', '{}')"
            " on conflict (slug) do nothing",
            {
                "id": iid(slug),
                "slug": slug,
                "name": slug.removeprefix("rx_").replace("_", " ").title(),
                "cat": category,
                "staple": staple,
                "tags": tags,
            },
        )
        for code, status in allergens.items():
            await owner_sql(
                "insert into app.ingredient_allergens (ingredient_id, allergen_code, status) values (:i, :a, :s)"
                " on conflict do nothing",
                {"i": iid(slug), "a": code, "s": status},
            )
    for r in RECIPES:
        recipe_id, version_id = rid(r["slug"]), uuid.uuid5(rid(r["slug"]), "v1")
        exists = await owner_sql("select 1 from app.recipes where id = :r", {"r": recipe_id})
        if exists:
            continue
        await owner_sql(
            "insert into app.recipes (id, slug, owner_type, status, trust_tier, published_at)"
            " values (:id, :slug, 'catalog', 'published', 3, now() - interval '200 days')",
            {"id": recipe_id, "slug": r["slug"]},
        )
        await owner_sql(
            "insert into app.recipe_versions (id, recipe_id, version_number, title, cuisine, meal_types, categories,"
            " steps, yield_servings, time_minutes, spice, review_state) values (:v, :r, 1, :t, :c, :m, :cat,"
            " array['Cook it.'], 2, :min, 0, 'reviewed')",
            {
                "v": version_id,
                "r": recipe_id,
                "t": r["slug"].removeprefix("rx_").replace("_", " ").title(),
                "c": r["cuisine"],
                "m": r["meal"],
                "cat": r["cat"],
                "min": r["minutes"],
            },
        )
        await owner_sql(
            "update app.recipes set current_version_id = :v where id = :r", {"v": version_id, "r": recipe_id}
        )
        for pos, ing in enumerate(r["ings"]):
            await owner_sql(
                "insert into app.recipe_ingredients (recipe_version_id, position, ingredient_id, amount, unit)"
                " values (:v, :p, :i, 100, 'g')",
                {"v": version_id, "p": pos, "i": iid(ing)},
            )


async def stock(owner_sql, household_id: str, *slugs: str, quantity: int | None = 1000) -> None:
    for slug in slugs:
        await owner_sql(
            "insert into app.pantry_lots (household_id, ingredient_id, quantity, unit, presence_state)"
            " values (:h, :i, :q, 'g', :p)",
            {
                "h": household_id,
                "i": iid(slug),
                "q": quantity,
                "p": "present" if quantity is not None else "unknown_amount",
            },
        )
