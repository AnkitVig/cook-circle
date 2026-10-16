"""Nutrition engine and rounding (§8, Part 1d): T06, T32, T48 and the display rounding rules.

Pure Decimal maths; synthetic values only.
"""

import uuid
from decimal import Decimal

import pytest

from cookcircle_api.common.errors import ApiError
from cookcircle_api.nutrition.engine import (
    Conversion,
    FoodData,
    Line,
    build_food_snapshot,
    build_snapshot,
    scale_snapshot,
)
from cookcircle_api.nutrition.rounding import NUTRIENT_CODES, display, value_string

D = Decimal


def food(**nutrients: str | None) -> FoodData:
    return FoodData(
        food_source_id=uuid.uuid4(),
        provider="CNF",
        data_version="CNF-TEST",
        description="Synthetic food",
        basis_amount=D(100),
        nutrients={k: (D(v) if v is not None else None) for k, v in nutrients.items()},
    )


FULL = food(
    energy_kcal="350",
    protein_g="20",
    carb_g="60",
    fat_g="2",
    fibre_g="10",
    sugars_g="3",
    sat_fat_g="0.4",
    sodium_mg="15",
)


@pytest.mark.parametrize(
    ("code", "value", "shown"),
    [
        ("energy_kcal", "512.38", "510"),
        ("energy_kcal", "512.5", "515"),
        ("energy_kcal", "2.4", "0"),
        ("protein_g", "28.41", "28"),
        ("protein_g", "28.5", "29"),
        ("fat_g", "0.44", "0.4"),
        ("fat_g", "0.96", "1"),
        ("fibre_g", "0", "0"),
        ("sodium_mg", "1234.4", "1235"),
        ("sodium_mg", "12.4", "10"),
    ],
)
def test_display_rounding_rules(code: str, value: str, shown: str) -> None:
    assert display(code, D(value)) == shown


def test_value_strings_keep_two_places_unrounded_for_display() -> None:
    assert value_string(D("512.384")) == "512.38"
    assert value_string(D("0.005")) == "0.01"


def test_complete_recipe_divides_by_servings_and_lists_sources() -> None:
    lines = [Line(name="Dal", amount=D(200), unit="g", food=FULL)]
    snap = build_snapshot(lines, 4)
    assert snap["basis"] == "per_serving" and snap["servings"] == 4
    assert snap["status"] == "complete"
    assert snap["nutrients"]["energy_kcal"] == {"value": "175.00", "display": "175"}
    assert snap["nutrients"]["protein_g"] == {"value": "10.00", "display": "10"}
    assert snap["missing"] == []
    assert snap["sources"] == [{"provider": "CNF", "version": "CNF-TEST"}]
    assert set(snap["nutrients"]) == set(NUTRIENT_CODES)


def test_t06_t32_unmapped_ingredient_is_partial_and_never_zero() -> None:
    lines = [
        Line(name="Dal", amount=D(200), unit="g", food=FULL),
        Line(name="Paneer", amount=D(250), unit="g", food=None),
    ]
    snap = build_snapshot(lines, 4)
    assert snap["status"] == "partial"
    for code in ("energy_kcal", "protein_g", "carb_g", "fat_g"):
        assert snap["nutrients"][code] is None
    assert snap["missing"] == list(NUTRIENT_CODES)
    assert any("Paneer" in a for a in snap["assumptions"])
    assert "0" not in str(snap["nutrients"].values())


def test_nothing_mapped_is_unknown() -> None:
    snap = build_snapshot([Line(name="Paneer", amount=D(250), unit="g")], 2)
    assert snap["status"] == "unknown" and snap["sources"] == []


def test_missing_single_nutrient_keeps_status_complete_but_nulls_that_nutrient() -> None:
    no_fibre = food(energy_kcal="876", protein_g="0.3", carb_g="0", fat_g="99.5", sodium_mg="2")
    snap = build_snapshot(
        [
            Line(name="Dal", amount=D(100), unit="g", food=FULL),
            Line(name="Ghee", amount=D(10), unit="g", food=no_fibre),
        ],
        2,
    )
    assert snap["status"] == "complete"
    assert snap["nutrients"]["fibre_g"] is None
    assert "fibre_g" in snap["missing"]


def test_no_conversion_means_missing_not_guessed() -> None:
    snap = build_snapshot([Line(name="Onion", amount=D(1), unit="pcs", food=FULL)], 1)
    assert snap["nutrients"]["energy_kcal"] is None
    assert any("no verified conversion from pcs" in a for a in snap["assumptions"])


def test_conversion_applies_grams_per_unit_and_edible_fraction() -> None:
    line = Line(
        name="Onion",
        amount=D(2),
        unit="pcs",
        conversion=Conversion(grams_per_unit=D(150), edible_fraction=D("0.9")),
        food=FULL,
    )
    assert line.edible_grams() == D("270.0")
    snap = build_snapshot([line], 1)
    assert snap["nutrients"]["energy_kcal"]["value"] == "945.00"


def test_optional_ingredients_are_excluded_and_say_so() -> None:
    lines = [
        Line(name="Dal", amount=D(100), unit="g", food=FULL),
        Line(name="Cashews", amount=D(30), unit="g", optional=True),
    ]
    snap = build_snapshot(lines, 1)
    assert snap["status"] == "complete"
    assert "Optional ingredients are not included" in snap["assumptions"]


def test_t48_scaling_one_to_one_and_a_half_portions_is_consistent() -> None:
    snap = build_snapshot([Line(name="Dal", amount=D(333), unit="g", food=FULL)], 4)
    scaled = scale_snapshot(snap, D("1.5"))
    assert scaled["basis"] == "portion" and scaled["portions"] == "1.5"
    for code in NUTRIENT_CODES:
        per_serving = D(snap["nutrients"][code]["value"])
        expected = per_serving * D("1.5")
        assert scaled["nutrients"][code]["value"] == value_string(expected)
        assert scaled["nutrients"][code]["display"] == display(code, expected)
    # One portion keeps the transported per-serving values exactly.
    assert {c: v["value"] for c, v in scale_snapshot(snap, D(1))["nutrients"].items()} == {
        c: v["value"] for c, v in snap["nutrients"].items()
    }


def test_scaling_keeps_unknown_unknown() -> None:
    snap = build_snapshot([Line(name="Paneer", amount=D(1), unit="g")], 1)
    assert all(v is None for v in scale_snapshot(snap, D(2))["nutrients"].values())


def test_food_amount_needs_a_conversion_for_non_gram_units() -> None:
    snap = build_food_snapshot(FULL, D(150), "g", None)
    assert snap["nutrients"]["energy_kcal"]["value"] == "525.00"
    assert snap["grams"] == "150.00"
    with pytest.raises(ApiError) as err:
        build_food_snapshot(FULL, D(1), "cup", None)
    assert err.value.status == 422 and err.value.code == "no_conversion"
