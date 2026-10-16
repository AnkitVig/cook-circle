"""Server-side nutrition engine (§8, Part 1d; constitution III and IV).

- Decimal only. `contribution = edible grams x nutrient per basis / basis`.
- An amount becomes grams only through a reviewed `unit_conversions` row (grams per unit and
  edible fraction). With no conversion, that ingredient's nutrients are missing; nothing is
  guessed (FR-07, D-016).
- A missing nutrient is `None`, never 0. A recipe nutrient is known only when every
  non-optional ingredient supplies it; otherwise the total would silently understate.
- Snapshots follow the Part 1d JSON shape and are frozen once a version is published.
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.catalog.models import (
    FoodNutrient,
    FoodSource,
    Ingredient,
    IngredientFoodMapping,
    RecipeIngredient,
    RecipeVersion,
    UnitConversion,
)
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.nutrition.rounding import CORE_CODES, NUTRIENT_CODES, display, value_string

Snapshot = dict[str, Any]

GRAMS_ASSUMPTION = "Gram amounts are treated as the edible portion"
OPTIONAL_ASSUMPTION = "Optional ingredients are not included"


@dataclass(frozen=True)
class FoodData:
    food_source_id: uuid.UUID
    provider: str
    data_version: str
    description: str
    basis_amount: Decimal
    # Only codes the source supplies; an absent code or a None value is missing.
    nutrients: Mapping[str, Decimal | None]


@dataclass(frozen=True)
class Conversion:
    grams_per_unit: Decimal
    edible_fraction: Decimal = Decimal(1)


@dataclass(frozen=True)
class Line:
    name: str
    amount: Decimal | None
    unit: str
    optional: bool = False
    conversion: Conversion | None = None
    food: FoodData | None = None

    def edible_grams(self) -> Decimal | None:
        if self.amount is None:
            return None
        if self.conversion is None:
            return Decimal(self.amount) if self.unit == "g" else None
        return Decimal(self.amount) * self.conversion.grams_per_unit * self.conversion.edible_fraction


def _nutrient_entry(code: str, value: Decimal | None) -> dict[str, str] | None:
    if value is None:
        return None
    return {"value": value_string(value), "display": display(code, value)}


def _status(nutrients: Mapping[str, Decimal | None], any_data: bool) -> str:
    """complete = all four core macros known; partial = some data; unknown = none."""
    if all(nutrients[c] is not None for c in CORE_CODES):
        return "complete"
    return "partial" if any_data else "unknown"


def _sources(foods: Iterable[FoodData]) -> list[dict[str, str]]:
    pairs = sorted({(f.provider, f.data_version) for f in foods})
    return [{"provider": p, "version": v} for p, v in pairs]


def build_snapshot(lines: Sequence[Line], servings: int, assumptions: Sequence[str] = ()) -> Snapshot:
    """Per-serving recipe snapshot in the Part 1d shape. Pure; no I/O."""
    servings_d = Decimal(servings)
    if servings_d <= 0:
        raise ValueError("servings must be positive")
    totals: dict[str, Decimal | None] = dict.fromkeys(NUTRIENT_CODES, Decimal(0))
    notes: list[str] = list(assumptions)
    used: list[FoodData] = []
    for line in lines:
        if line.optional:
            if OPTIONAL_ASSUMPTION not in notes:
                notes.append(OPTIONAL_ASSUMPTION)
            continue
        grams = line.edible_grams()
        if line.food is None:
            notes.append(f"{line.name}: no reviewed nutrition data yet, so totals that need it are unknown")
        elif grams is None:
            notes.append(f"{line.name}: no verified conversion from {line.unit} to grams")
        if line.unit == "g" and line.conversion is None and GRAMS_ASSUMPTION not in notes:
            notes.append(GRAMS_ASSUMPTION)
        if line.food is None or grams is None:
            totals = dict.fromkeys(NUTRIENT_CODES)
            continue
        used.append(line.food)
        for code in NUTRIENT_CODES:
            per_basis = line.food.nutrients.get(code)
            current = totals[code]
            if per_basis is None or current is None:
                totals[code] = None
                continue
            totals[code] = current + grams * per_basis / line.food.basis_amount
    per_serving = {c: (v / servings_d if v is not None else None) for c, v in totals.items()}
    return {
        "basis": "per_serving",
        "servings": servings,
        "status": _status(per_serving, bool(used)),
        "nutrients": {c: _nutrient_entry(c, per_serving[c]) for c in NUTRIENT_CODES},
        "missing": [c for c in NUTRIENT_CODES if per_serving[c] is None],
        "assumptions": notes,
        "sources": _sources(used),
    }


def snapshot_value(snapshot: Snapshot, code: str) -> Decimal | None:
    entry = (snapshot.get("nutrients") or {}).get(code)
    return Decimal(entry["value"]) if entry else None


def scale_snapshot(snapshot: Snapshot, portions: Decimal) -> Snapshot:
    """Nutrition for `portions` servings, scaled from the stored per-serving values.

    Scaling uses the stored decimal strings, so the app and the server compute the same figure
    for the same portion (T48). Display strings are re-rounded from the scaled value.
    """
    if portions <= 0:
        raise ValueError("portions must be positive")
    scaled: Snapshot = {
        **snapshot,
        "basis": "portion",
        "portions": format(portions.normalize(), "f"),
        "nutrients": {},
    }
    for code in NUTRIENT_CODES:
        base = snapshot_value(snapshot, code)
        scaled["nutrients"][code] = _nutrient_entry(code, base * portions if base is not None else None)
    return scaled


def build_food_snapshot(
    food: FoodData, amount: Decimal, unit: str, conversion: Conversion | None
) -> Snapshot:
    line = Line(name=food.description, amount=amount, unit=unit, conversion=conversion, food=food)
    grams = line.edible_grams()
    if grams is None:
        raise ApiError(
            422,
            "no_conversion",
            "No verified conversion for this unit",
            f"Log this food in grams, or ask for a reviewed {unit}-to-grams conversion.",
        )
    nutrients: dict[str, Decimal | None] = {}
    for code in NUTRIENT_CODES:
        per_basis = food.nutrients.get(code)
        nutrients[code] = grams * per_basis / food.basis_amount if per_basis is not None else None
    any_data = any(v is not None for v in nutrients.values())
    assumptions = []
    if conversion is not None and unit != "g":
        assumptions.append(f"1 {unit} = {value_string(conversion.grams_per_unit)} g")
    return {
        "basis": "amount",
        "amount": format(amount.normalize(), "f"),
        "unit": unit,
        "grams": value_string(grams),
        "servings": 1,
        "status": _status(nutrients, any_data),
        "nutrients": {c: _nutrient_entry(c, nutrients[c]) for c in NUTRIENT_CODES},
        "missing": [c for c in NUTRIENT_CODES if nutrients[c] is None],
        "assumptions": assumptions,
        "sources": _sources([food]),
    }


# ---------------------------------------------------------------- database loading


async def load_foods(session: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, FoodData]:
    id_list = list(set(ids))
    if not id_list:
        return {}
    sources = (await session.execute(select(FoodSource).where(FoodSource.id.in_(id_list)))).scalars().all()
    rows = (
        await session.execute(select(FoodNutrient).where(FoodNutrient.food_source_id.in_(id_list)))
    ).scalars()
    per_food: dict[uuid.UUID, dict[str, Decimal | None]] = {}
    for n in rows:
        per_food.setdefault(n.food_source_id, {})[n.nutrient_code] = n.value
    return {
        s.id: FoodData(
            food_source_id=s.id,
            provider=s.provider,
            data_version=s.data_version,
            description=s.description,
            basis_amount=s.basis_amount,
            nutrients=per_food.get(s.id, {}),
        )
        for s in sources
    }


async def reviewed_mappings(
    session: AsyncSession, ingredient_ids: Iterable[uuid.UUID]
) -> dict[tuple[uuid.UUID, str], IngredientFoodMapping]:
    ids = list(set(ingredient_ids))
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(IngredientFoodMapping).where(
                IngredientFoodMapping.ingredient_id.in_(ids),
                IngredientFoodMapping.review_status == "reviewed",
            )
        )
    ).scalars()
    return {(m.ingredient_id, m.food_state): m for m in rows}


async def conversions_for(
    session: AsyncSession, ingredient_ids: Iterable[uuid.UUID]
) -> dict[tuple[uuid.UUID, str, str], Conversion]:
    ids = list(set(ingredient_ids))
    if not ids:
        return {}
    rows = (
        await session.execute(select(UnitConversion).where(UnitConversion.ingredient_id.in_(ids)))
    ).scalars()
    return {
        (c.ingredient_id, c.from_unit, c.food_state): Conversion(c.grams, c.edible_fraction) for c in rows
    }


async def recipe_lines(session: AsyncSession, version_id: uuid.UUID) -> list[Line]:
    rows = (
        await session.execute(
            select(RecipeIngredient, Ingredient.canonical_name)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(RecipeIngredient.recipe_version_id == version_id)
            .order_by(RecipeIngredient.position)
        )
    ).all()
    ingredient_ids = [ri.ingredient_id for ri, _ in rows]
    mappings = await reviewed_mappings(session, ingredient_ids)
    conversions = await conversions_for(session, ingredient_ids)
    foods = await load_foods(session, [m.food_source_id for m in mappings.values()])
    lines = []
    for ri, name in rows:
        mapping = mappings.get((ri.ingredient_id, ri.food_state))
        lines.append(
            Line(
                name=name,
                amount=ri.amount,
                unit=ri.unit,
                optional=ri.optional,
                conversion=conversions.get((ri.ingredient_id, ri.unit, ri.food_state)),
                food=foods.get(mapping.food_source_id) if mapping else None,
            )
        )
    return lines


async def compute_version_snapshot(session: AsyncSession, version_id: uuid.UUID) -> Snapshot:
    version = await session.get(RecipeVersion, version_id)
    if version is None:
        raise not_found("Recipe version")
    lines = await recipe_lines(session, version_id)
    return build_snapshot(lines, version.yield_servings, version.nutrition_assumptions or [])


async def food_amount_snapshot(
    session: AsyncSession, food_source_id: uuid.UUID, amount: Decimal, unit: str
) -> Snapshot:
    """Nutrients for an amount of a catalog food (intake logging, FR-09).

    Grams always work. Other units need a reviewed conversion on an ingredient whose reviewed
    mapping points at this food; otherwise 422 `no_conversion`.
    """
    if amount <= 0:
        raise ApiError(422, "invalid_amount", "Amount must be positive")
    foods = await load_foods(session, [food_source_id])
    food = foods.get(food_source_id)
    if food is None:
        raise not_found("Food")
    conversion: Conversion | None = None
    if unit != "g":
        row = (
            await session.execute(
                select(UnitConversion)
                .join(
                    IngredientFoodMapping,
                    (IngredientFoodMapping.ingredient_id == UnitConversion.ingredient_id)
                    & (IngredientFoodMapping.food_state == UnitConversion.food_state),
                )
                .where(
                    IngredientFoodMapping.food_source_id == food_source_id,
                    IngredientFoodMapping.review_status == "reviewed",
                    UnitConversion.from_unit == unit,
                )
                .order_by(UnitConversion.ingredient_id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is not None:
            conversion = Conversion(row.grams, row.edible_fraction)
    return build_food_snapshot(food, amount, unit, conversion)
