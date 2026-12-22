"""Pure engine tests (no database): safety boundary, personalization, diversity, exploration."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cookcircle_api.recommendations import engine as e

NOW = datetime(2026, 10, 15, 18, 30, tzinfo=UTC)  # a Thursday evening -> dinner


def ing(
    name: str,
    *,
    tags: set[str] | None = None,
    allergens: dict[str, str] | None = None,
    staple: bool = False,
    category: str = "produce",
) -> e.IngredientInfo:
    return e.IngredientInfo(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, name),
        name=name,
        category=category,
        is_staple=staple,
        diet_tags=frozenset(tags or set()),
        allergens=allergens or {},
    )


INGS = {
    i.name: i
    for i in [
        ing("paneer", tags={"dairy"}, allergens={"milk": "contains"}),
        ing("spinach"),
        ing("onion", tags={"root_veg"}),
        ing("tomato"),
        ing("toor_dal", category="pulses"),
        ing("rice", category="grains"),
        ing("chicken", tags={"poultry"}),
        ing("salmon", tags={"fish"}, allergens={"fish": "contains"}),
        ing("peanut_butter", allergens={"peanut": "contains"}, category="pantry"),
        ing("oats", category="grains", allergens={"wheat": "unknown"}),
        ing("salt", staple=True, category="staples"),
        ing("pasta", category="grains", allergens={"wheat": "contains"}),
        ing("cheddar", tags={"dairy"}, allergens={"milk": "contains"}),
    ]
}


def recipe(
    slug: str,
    cuisine: str,
    names: list[str],
    *,
    minutes: int = 30,
    meal: str = "dinner",
    categories: set[str] | None = None,
    spice: int = 0,
    kcal: str | None = None,
    protein: str | None = None,
    published_days_ago: int = 200,
) -> e.RecipeDoc:
    rid = uuid.uuid5(uuid.NAMESPACE_URL, slug)
    return e.RecipeDoc(
        recipe_id=rid,
        version_id=uuid.uuid5(rid, "v1"),
        slug=slug,
        title=slug.replace("_", " ").title(),
        emoji=None,
        cuisine=cuisine,
        meal_types=frozenset({meal}),
        categories=frozenset(categories or {slug}),
        minutes=minutes,
        servings=2,
        spice=spice,
        lines=tuple(e.RecipeLine(INGS[n].id, Decimal(100), "g", False) for n in names),
        nutrition=e.Nutrition(Decimal(kcal), Decimal(protein), None, None) if kcal and protein else None,
        published_at=NOW - timedelta(days=published_days_ago),
    )


RECIPES = [
    recipe("palak_paneer", "indian", ["paneer", "spinach", "onion", "salt"], categories={"curry"}),
    recipe("dal_tadka", "indian", ["toor_dal", "onion", "tomato", "salt"], categories={"dal"}),
    recipe("jeera_rice", "indian", ["rice", "salt"], minutes=20, categories={"rice"}),
    recipe("chicken_curry", "indian", ["chicken", "onion", "tomato", "salt"], categories={"curry"}, spice=2),
    recipe("maple_salmon", "canadian", ["salmon", "salt"], minutes=25, categories={"fish"}),
    recipe(
        "pb_oats",
        "american",
        ["oats", "peanut_butter"],
        minutes=10,
        meal="breakfast",
        categories={"breakfast"},
    ),
    recipe("mac_and_cheese", "american", ["pasta", "cheddar", "salt"], minutes=25, categories={"pasta"}),
    recipe("paneer_rice_bowl", "indian", ["paneer", "rice", "spinach", "salt"], categories={"bowl"}),
]
WORLD = e.World(recipes=RECIPES, ingredients={i.id: i for i in INGS.values()})


def stock(*names: str, use_soon: set[str] | None = None) -> list[e.PantryEntry]:
    return [e.PantryEntry(INGS[n].id, Decimal(1000), "g", n in (use_soon or set())) for n in names]


def slugs(items: list[e.Scored]) -> list[str]:
    return [s.doc.slug for s in items]


def all_slugs(result: e.Result) -> set[str]:
    return set(slugs(result.today)) | {s.doc.slug for r in result.rows for s in r.items}


def test_allergens_and_diets_never_pass_even_with_full_pantry() -> None:
    pantry = stock(*INGS)
    ctx = e.UserContext(now=NOW, allergens={"milk", "peanut"}, diet_pattern="vegetarian")
    seen = all_slugs(e.recommend(ctx, WORLD, pantry))
    assert not seen & {
        "palak_paneer",
        "mac_and_cheese",
        "paneer_rice_bowl",
        "pb_oats",
        "chicken_curry",
        "maple_salmon",
    }
    assert "dal_tadka" in seen


def test_unknown_allergen_status_is_not_compatible() -> None:
    ctx = e.UserContext(now=NOW, allergens={"wheat"})
    assert "pb_oats" not in all_slugs(e.recommend(ctx, WORLD, stock(*INGS)))


def test_jain_excludes_root_vegetables_and_household_shared_allergen_applies() -> None:
    ctx = e.UserContext(now=NOW, diet_pattern="jain", allergens={"fish"})
    seen = all_slugs(e.recommend(ctx, WORLD, stock(*INGS)))
    assert "dal_tadka" not in seen and "maple_salmon" not in seen and "jeera_rice" in seen


def test_use_what_we_have_returns_only_fully_stocked_and_honest_empty() -> None:
    ctx = e.UserContext(now=NOW, mode="use_what_we_have")
    result = e.recommend(ctx, WORLD, stock("rice", "salt"))
    assert slugs(result.today) == ["jeera_rice"]
    assert e.recommend(ctx, WORLD, []).today == []


def test_unknown_amount_counts_as_check_amount_not_have() -> None:
    pantry = [
        e.PantryEntry(INGS["rice"].id, None, "g", False),
        e.PantryEntry(INGS["salt"].id, None, "g", False),
    ]
    cov = e.coverage(RECIPES[2], 2, {p.ingredient_id: p for p in pantry})
    assert cov.have == () and len(cov.check_amount) == 2


def test_today_is_diverse() -> None:
    ctx = e.UserContext(now=NOW)
    today = e.recommend(ctx, WORLD, stock(*INGS)).today
    assert len(today) == 5
    cuisines = [s.doc.cuisine for s in today]
    assert len(set(cuisines)) >= 2


def test_personalization_learns_from_cooks_and_powers_because_you_cooked() -> None:
    pantry = stock(*INGS)
    dal = RECIPES[1]
    world = e.World(
        recipes=RECIPES,
        ingredients=WORLD.ingredients,
        similarity={dal.recipe_id: [(RECIPES[3].recipe_id, 0.8), (RECIPES[0].recipe_id, 0.6)]},
    )
    taste: dict[tuple[str, str], float] = {}
    for _ in range(3):
        for k, v in e.taste_updates(dal, "cook", world).items():
            taste[k] = taste.get(k, 0.0) + v
    signals = e.Signals(taste=taste, recent_cooks=[(dal.recipe_id, 1.0)])
    ctx = e.UserContext(now=NOW, personalization=True, exploration=False, spice_level=2)
    result = e.recommend(ctx, world, pantry, signals)
    row = next(r for r in result.rows if r.key.startswith("because_you_cooked:"))
    assert row.params["recipe"] == dal.title
    assert {s.doc.slug for s in row.items} >= {"chicken_curry"}
    # Cooked two days... one day ago: a repeat is pushed down, not offered first.
    assert result.today[0].doc.slug != "dal_tadka"


def test_without_consent_history_is_ignored() -> None:
    dal = RECIPES[1]
    signals = e.Signals(taste={("cuisine", "american"): 50.0}, recent_cooks=[(dal.recipe_id, 0.5)])
    ctx = e.UserContext(now=NOW, personalization=False)
    result = e.recommend(ctx, WORLD, stock(*INGS), signals)
    assert result.ranking_mode == "deterministic"
    assert not any(r.key.startswith("because_you_cooked") for r in result.rows)
    assert all(s.facts["source"] != "explore" for s in result.today)


def test_hidden_and_skipped_today_are_excluded() -> None:
    signals = e.Signals(hidden={RECIPES[0].recipe_id}, skipped_today={RECIPES[1].recipe_id})
    seen = all_slugs(e.recommend(e.UserContext(now=NOW), WORLD, stock(*INGS), signals))
    assert "palak_paneer" not in seen and "dal_tadka" not in seen


def test_exploration_slot_logs_a_valid_propensity_and_is_reproducible() -> None:
    pop = {r.recipe_id: e.Popularity(impressions=50, cooks=i * 3) for i, r in enumerate(RECIPES)}
    world = e.World(recipes=RECIPES, ingredients=WORLD.ingredients, popularity=pop)
    ctx = e.UserContext(now=NOW, personalization=True)
    a = e.recommend(ctx, world, stock(*INGS), e.Signals(), seed=7)
    b = e.recommend(ctx, world, stock(*INGS), e.Signals(), seed=7)
    assert slugs(a.today) == slugs(b.today)
    explore = [s for s in a.today if s.facts["source"] == "explore"]
    assert len(explore) == 1 and 0 < (explore[0].propensity or 0) <= 1


def test_trending_row_requires_k_anonymity() -> None:
    few = {RECIPES[0].recipe_id: e.Popularity(trending_score=99, distinct_households_7d=4)}
    many = {
        RECIPES[0].recipe_id: e.Popularity(trending_score=99, distinct_households_7d=5),
        RECIPES[1].recipe_id: e.Popularity(trending_score=50, distinct_households_7d=9),
    }
    for pop, expected in ((few, False), (many, True)):
        world = e.World(recipes=RECIPES, ingredients=WORLD.ingredients, popularity=pop)
        rows = e.recommend(e.UserContext(now=NOW), world, stock(*INGS)).rows
        assert any(r.key == "trending" for r in rows) is expected


def test_unknown_nutrition_disables_macro_fit_instead_of_scoring_zero() -> None:
    ctx = e.UserContext(now=NOW, targets=e.Targets(mode="custom", kcal=Decimal(2000), protein_g=Decimal(150)))
    no_nutrition = e.score_candidate(
        RECIPES[2], "catalog", e.Coverage((), (), (), ()), ctx, e.Signals(), WORLD, 0.0, 0.0
    )
    assert no_nutrition.features["macro_fit"] is None
    with_nutrition = recipe("protein_bowl", "american", ["chicken", "rice"], kcal="650", protein="55")
    scored = e.score_candidate(
        with_nutrition, "catalog", e.Coverage((), (), (), ()), ctx, e.Signals(), WORLD, 0.0, 0.0
    )
    assert scored.features["macro_fit"] is not None and scored.features["macro_fit"] > 0.5


def test_use_soon_ingredients_get_their_own_row_and_boost() -> None:
    pantry = stock(*INGS, use_soon={"spinach"})
    result = e.recommend(e.UserContext(now=NOW), WORLD, pantry)
    row = next(r for r in result.rows if r.key == "use_soon")
    assert {s.doc.slug for s in row.items} <= {"palak_paneer", "paneer_rice_bowl"}


def test_breakfast_context_prefers_breakfast_in_the_morning() -> None:
    morning = NOW.replace(hour=8)
    today = e.recommend(e.UserContext(now=morning), WORLD, stock(*INGS)).today
    assert today[0].doc.slug == "pb_oats"
