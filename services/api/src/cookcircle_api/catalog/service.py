"""Catalog service: search, recipe views, the publish gate and mapping review (E03).

Other modules (recommendations, cooking, intake) call these functions in-process; they never
go through HTTP. RLS decides visibility: callers pass the request's scoped session.
"""

import uuid
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.catalog import schemas as s
from cookcircle_api.catalog.importers.cnf import ATTRIBUTION as CNF_ATTRIBUTION
from cookcircle_api.catalog.models import (
    ContentRights,
    FoodSource,
    Ingredient,
    IngredientAlias,
    IngredientAllergen,
    IngredientFoodMapping,
    Recipe,
    RecipeIngredient,
    RecipeVersion,
    UnitConversion,
)
from cookcircle_api.common.errors import ApiError, conflict, not_found
from cookcircle_api.common.ops import utcnow
from cookcircle_api.nutrition.engine import Snapshot, compute_version_snapshot, scale_snapshot

DRAFT_LABEL = "draft, not yet reviewed"
SOURCE_LABELS = {
    "CNF": "Canadian Nutrient File (Health Canada)",
    "FDC": "USDA FoodData Central",
    "MANUAL": "CookCircle manual entry",
}
_AMOUNT_QUANTUM = Decimal("0.001")


def _dec(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def normalize_query(q: str) -> str:
    return " ".join(q.strip().lower().split())


# ---------------------------------------------------------------- ingredients

SEARCH_SQL = """
with hits as (
  select i.id from app.ingredients i
   where lower(i.canonical_name) like :contains escape '\\'
      or lower(i.canonical_name) operator(extensions.%) :q
  union
  select a.ingredient_id from app.ingredient_aliases a
   where a.normalized_alias like :contains escape '\\'
      or a.normalized_alias operator(extensions.%) :q
),
ranked as (
  select i.id, i.canonical_name,
    case when lower(i.canonical_name) = :q then 0
         when lower(i.canonical_name) like :prefix escape '\\' then 1
         when lower(i.canonical_name) like :word escape '\\' then 2
         when lower(i.canonical_name) like :contains escape '\\' then 3
         else 4 end as name_rank,
    (select a.alias from app.ingredient_aliases a where a.ingredient_id = i.id
       order by case when a.normalized_alias = :q then 0
                     when a.normalized_alias like :prefix escape '\\' then 1
                     when a.normalized_alias like :word escape '\\' then 2
                     when a.normalized_alias like :contains escape '\\' then 3
                     else 4 end,
                extensions.similarity(a.normalized_alias, :q) desc, a.alias
       limit 1) as best_alias,
    (select min(case when a.normalized_alias = :q then 0
                     when a.normalized_alias like :prefix escape '\\' then 1
                     when a.normalized_alias like :word escape '\\' then 2
                     when a.normalized_alias like :contains escape '\\' then 3
                     else 4 end)
       from app.ingredient_aliases a where a.ingredient_id = i.id) as alias_rank,
    extensions.similarity(lower(i.canonical_name), :q) as sim
  from app.ingredients i join hits h on h.id = i.id
  where (cast(:cuisine as text) is null or :cuisine = any(i.cuisines))
    and (cast(:category as text) is null or i.category = :category)
)
select id, best_alias, least(name_rank, coalesce(alias_rank, 9)) as rank, name_rank, alias_rank
from ranked
order by least(name_rank, coalesce(alias_rank, 9)), sim desc, canonical_name
limit :limit
"""


async def search_ingredients(
    session: AsyncSession, q: str | None, cuisine: str | None, category: str | None, limit: int = 20
) -> list[s.IngredientOut]:
    """Typeahead over canonical names and aliases ("jeera" finds cumin); prefix matches first."""
    query = normalize_query(q or "")
    if not query:
        stmt = select(Ingredient).order_by(Ingredient.category, Ingredient.canonical_name).limit(500)
        if cuisine:
            stmt = stmt.where(Ingredient.cuisines.contains([cuisine]))
        if category:
            stmt = stmt.where(Ingredient.category == category)
        rows = list((await session.execute(stmt)).scalars())
        return await ingredient_outs(session, rows)
    esc = _like_escape(query)
    hits = (
        await session.execute(
            text(SEARCH_SQL),
            {
                "q": query,
                "prefix": f"{esc}%",
                "word": f"% {esc}%",
                "contains": f"%{esc}%",
                "cuisine": cuisine,
                "category": category,
                "limit": limit,
            },
        )
    ).all()
    by_id = {
        i.id: i
        for i in (
            await session.execute(select(Ingredient).where(Ingredient.id.in_([h.id for h in hits])))
        ).scalars()
    }
    ordered = [by_id[h.id] for h in hits if h.id in by_id]
    matched = {
        h.id: h.best_alias
        for h in hits
        if h.best_alias is not None and h.alias_rank is not None and h.alias_rank < h.name_rank
    }
    outs = await ingredient_outs(session, ordered)
    for out in outs:
        out.matched_alias = matched.get(out.id)
    return outs


async def ingredient_outs(session: AsyncSession, rows: Sequence[Ingredient]) -> list[s.IngredientOut]:
    ids = [r.id for r in rows]
    aliases: dict[uuid.UUID, list[str]] = {}
    allergens: dict[uuid.UUID, list[s.AllergenLink]] = {}
    if ids:
        for a in (
            await session.execute(
                select(IngredientAlias)
                .where(IngredientAlias.ingredient_id.in_(ids))
                .order_by(IngredientAlias.alias)
            )
        ).scalars():
            aliases.setdefault(a.ingredient_id, []).append(a.alias)
        for link in (
            await session.execute(
                select(IngredientAllergen)
                .where(IngredientAllergen.ingredient_id.in_(ids))
                .order_by(IngredientAllergen.allergen_code)
            )
        ).scalars():
            allergens.setdefault(link.ingredient_id, []).append(
                s.AllergenLink(code=link.allergen_code, status=link.status)  # type: ignore[arg-type]
            )
    return [
        s.IngredientOut(
            id=r.id,
            slug=r.slug,
            name=r.canonical_name,
            emoji=r.emoji,
            category=r.category,
            food_state=r.food_state,
            default_unit=r.default_unit,
            is_staple=r.is_staple,
            cuisines=list(r.cuisines),
            diet_tags=list(r.diet_tags),
            use_soon_days=r.use_soon_days,
            review_status=r.review_status,
            aliases=aliases.get(r.id, []),
            allergens=allergens.get(r.id, []),
        )
        for r in rows
    ]


async def ingredient_detail(session: AsyncSession, ingredient_id: uuid.UUID) -> s.IngredientDetail:
    row = await session.get(Ingredient, ingredient_id)
    if row is None:
        raise not_found("Ingredient")
    (base,) = await ingredient_outs(session, [row])
    conversions = (
        await session.execute(
            select(UnitConversion)
            .where(UnitConversion.ingredient_id == ingredient_id)
            .order_by(UnitConversion.from_unit)
        )
    ).scalars()
    mapped = (
        await session.execute(
            select(IngredientFoodMapping, FoodSource)
            .join(FoodSource, FoodSource.id == IngredientFoodMapping.food_source_id)
            .where(
                IngredientFoodMapping.ingredient_id == ingredient_id,
                IngredientFoodMapping.food_state == row.food_state,
                IngredientFoodMapping.review_status == "reviewed",
            )
        )
    ).first()
    return s.IngredientDetail(
        **base.model_dump(),
        conversions=[
            s.ConversionOut(
                unit=c.from_unit,
                food_state=c.food_state,
                grams=_dec(c.grams),
                edible_fraction=_dec(c.edible_fraction),
                source=c.source,
            )
            for c in conversions
        ],
        nutrition_food=s.MappedFood(
            food_id=mapped[1].id,
            description=mapped[1].description,
            provider=mapped[1].provider,
            data_version=mapped[1].data_version,
            confidence=_dec(mapped[0].confidence),
        )
        if mapped
        else None,
    )


# ---------------------------------------------------------------- recipes


def nutrition_model(snapshot: dict[str, Any] | None) -> s.Nutrition | None:
    return s.Nutrition.model_validate(snapshot) if snapshot else None


def review_label(review_state: str) -> str:
    return "reviewed" if review_state == "reviewed" else DRAFT_LABEL


def _summary(recipe: Recipe, v: RecipeVersion) -> dict[str, Any]:
    return {
        "id": recipe.id,
        "slug": recipe.slug,
        "status": recipe.status,
        "version_id": v.id,
        "version_number": v.version_number,
        "title": v.title,
        "emoji": v.emoji,
        "cuisine": v.cuisine,
        "meal_types": list(v.meal_types),
        "categories": list(v.categories),
        "time_minutes": v.time_minutes,
        "yield_servings": v.yield_servings,
        "spice": v.spice,
        "review_state": v.review_state,
        "review_label": review_label(v.review_state),
        "nutrition": nutrition_model(v.nutrition_snapshot),
    }


async def list_recipes(
    session: AsyncSession, cuisine: str | None, meal_type: str | None, limit: int = 100
) -> list[s.RecipeSummary]:
    stmt = (
        select(Recipe, RecipeVersion)
        .join(RecipeVersion, RecipeVersion.id == Recipe.current_version_id)
        .where(Recipe.status == "published", Recipe.owner_type == "catalog")
        .order_by(RecipeVersion.title)
        .limit(limit)
    )
    if cuisine:
        stmt = stmt.where(RecipeVersion.cuisine == cuisine)
    if meal_type:
        stmt = stmt.where(RecipeVersion.meal_types.contains([meal_type]))
    return [s.RecipeSummary(**_summary(r, v)) for r, v in (await session.execute(stmt)).all()]


async def find_recipe(session: AsyncSession, id_or_slug: str) -> Recipe:
    rid: uuid.UUID | None
    try:
        rid = uuid.UUID(id_or_slug)
        condition = Recipe.id == rid
    except ValueError:
        rid = None
        condition = Recipe.slug == id_or_slug
    recipe = (
        await session.execute(select(Recipe).where(condition, Recipe.owner_type == "catalog"))
    ).scalar_one_or_none()
    if recipe is None:
        withdrawn = (
            await session.execute(
                text("select app.is_withdrawn_catalog_recipe(:i, :s)"),
                {"i": rid, "s": None if rid else id_or_slug},
            )
        ).scalar_one()
        if withdrawn:
            raise ApiError(410, "recipe_withdrawn", "This recipe is no longer available")
        raise not_found("Recipe")
    return recipe


def scale_amount(amount: Decimal | None, factor: Decimal) -> str | None:
    """Deterministic: amount x servings / yield, to 0.001, half-up (FR-07)."""
    if amount is None:
        return None
    return _dec((amount * factor).quantize(_AMOUNT_QUANTUM, rounding=ROUND_HALF_UP))


async def recipe_detail(session: AsyncSession, id_or_slug: str, servings: Decimal | None) -> s.RecipeDetail:
    recipe = await find_recipe(session, id_or_slug)
    if recipe.status == "withdrawn":
        raise ApiError(410, "recipe_withdrawn", "This recipe is no longer available")
    if recipe.current_version_id is None:
        raise not_found("Recipe")
    version = await session.get(RecipeVersion, recipe.current_version_id)
    if version is None:
        raise not_found("Recipe")
    wanted = servings if servings is not None else Decimal(version.yield_servings)
    factor = wanted / Decimal(version.yield_servings)
    rows = (
        await session.execute(
            select(RecipeIngredient, Ingredient)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(RecipeIngredient.recipe_version_id == version.id)
            .order_by(RecipeIngredient.position)
        )
    ).all()
    rights = await session.get(ContentRights, version.rights_id) if version.rights_id else None
    snapshot = version.nutrition_snapshot
    return s.RecipeDetail(
        **_summary(recipe, version),
        summary=version.summary,
        steps=list(version.steps),
        equipment=list(version.equipment),
        servings=_dec(wanted),
        scale=_dec(factor.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        ingredients=[
            s.RecipeIngredientOut(
                ingredient_id=ing.id,
                slug=ing.slug,
                name=ing.canonical_name,
                emoji=ing.emoji,
                amount=scale_amount(ri.amount, factor),
                unit=ri.unit,
                optional=ri.optional,
                preparation_note=ri.preparation_note,
            )
            for ri, ing in rows
        ],
        nutrition_for_servings=nutrition_model(scale_snapshot(snapshot, wanted)) if snapshot else None,
        source=s.RecipeSource(
            owner=rights.owner,
            attribution=rights.attribution,
            license_type=rights.license_type,
            source_url=rights.source_url,
        )
        if rights
        else None,
        nutrition_attribution=_nutrition_attribution(snapshot),
    )


def _nutrition_attribution(snapshot: Snapshot | None) -> str | None:
    if not snapshot or not snapshot.get("sources"):
        return None
    names = []
    for src in snapshot["sources"]:
        label = SOURCE_LABELS.get(src["provider"], src["provider"])
        if label not in names:
            names.append(label)
    return "Nutrition data: " + " and ".join(names)


# ---------------------------------------------------------------- foods


def food_out(f: FoodSource, ingredient: Ingredient | None = None) -> s.FoodOut:
    label = SOURCE_LABELS.get(f.provider, f.provider)
    if f.provider == "CNF":
        label = CNF_ATTRIBUTION
    return s.FoodOut(
        id=f.id,
        description=f.description,
        description_fr=f.description_fr,
        provider=f.provider,
        data_version=f.data_version,
        food_state=f.food_state,
        source_label=label,
        ingredient_id=ingredient.id if ingredient else None,
        ingredient_name=ingredient.canonical_name if ingredient else None,
    )


async def search_foods(session: AsyncSession, q: str, limit: int = 20) -> list[s.FoodOut]:
    """Foods with a reviewed ingredient mapping, matched on food, ingredient or alias names."""
    query = normalize_query(q)
    esc = _like_escape(query)
    contains, prefix = f"%{esc}%", f"{esc}%"
    alias_hit = (
        select(IngredientAlias.ingredient_id)
        .where(IngredientAlias.normalized_alias.like(contains, escape="\\"))
        .scalar_subquery()
    )
    name = func.lower(Ingredient.canonical_name)
    stmt = (
        select(FoodSource, Ingredient)
        .join(IngredientFoodMapping, IngredientFoodMapping.food_source_id == FoodSource.id)
        .join(Ingredient, Ingredient.id == IngredientFoodMapping.ingredient_id)
        .where(IngredientFoodMapping.review_status == "reviewed")
        .where(
            func.lower(FoodSource.description).like(contains, escape="\\")
            | name.like(contains, escape="\\")
            | Ingredient.id.in_(alias_hit)
        )
        .order_by(name.like(prefix, escape="\\").desc(), Ingredient.canonical_name, FoodSource.description)
        .limit(limit)
    )
    return [food_out(f, i) for f, i in (await session.execute(stmt)).all()]


# ---------------------------------------------------------------- publish gate


async def publish_check(
    session: AsyncSession, version: RecipeVersion, *, allow_partial: bool
) -> tuple[list[str], list[str], Snapshot]:
    """Blockers for publishing `version` (FR-12): rights, review, ingredients, nutrition coverage."""
    blockers: list[str] = []
    if version.review_state != "reviewed":
        blockers.append("version_not_reviewed")
    rights = await session.get(ContentRights, version.rights_id) if version.rights_id else None
    if rights is None:
        blockers.append("rights_missing")
    elif not rights.display_allowed:
        blockers.append("rights_display_not_allowed")
    elif rights.expires_at is not None and rights.expires_at <= utcnow():
        blockers.append("rights_expired")
    rows = (
        await session.execute(
            select(RecipeIngredient, Ingredient)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(RecipeIngredient.recipe_version_id == version.id)
            .order_by(RecipeIngredient.position)
        )
    ).all()
    for _, ing in rows:
        if ing.review_status != "reviewed":
            blockers.append(f"ingredient_not_reviewed:{ing.slug}")
    reviewed = {
        (m.ingredient_id, m.food_state)
        for m in (
            await session.execute(
                select(IngredientFoodMapping).where(
                    IngredientFoodMapping.ingredient_id.in_([ri.ingredient_id for ri, _ in rows]),
                    IngredientFoodMapping.review_status == "reviewed",
                )
            )
        ).scalars()
    }
    unmapped = [
        ing.slug for ri, ing in rows if not ri.optional and (ri.ingredient_id, ri.food_state) not in reviewed
    ]
    snapshot = (
        version.nutrition_snapshot
        if version.published_at is not None and version.nutrition_snapshot is not None
        else await compute_version_snapshot(session, version.id)
    )
    if snapshot["status"] != "complete" and not allow_partial:
        blockers.append("nutrition_incomplete")
    return blockers, unmapped, snapshot


async def publish_version(
    session: AsyncSession, recipe: Recipe, version: RecipeVersion, *, allow_partial: bool
) -> Snapshot:
    if version.recipe_id != recipe.id:
        raise not_found("Recipe version")
    blockers, unmapped, snapshot = await publish_check(session, version, allow_partial=allow_partial)
    if blockers:
        raise conflict(
            "publish_blocked",
            "This version can't be published yet",
            ", ".join(blockers),
            blockers=blockers,
            unmapped_ingredients=unmapped,
        )
    now = utcnow()
    if version.published_at is None:
        # First publication freezes the snapshot; later re-publication reuses it (constitution III).
        version.nutrition_snapshot = snapshot
        version.published_at = now
    recipe.current_version_id = version.id
    recipe.status = "published"
    recipe.published_at = recipe.published_at or now
    recipe.withdrawn_at = None
    await session.flush()
    return snapshot


# ---------------------------------------------------------------- mapping review


async def mapping_out(session: AsyncSession, m: IngredientFoodMapping) -> s.MappingOut:
    ing = await session.get(Ingredient, m.ingredient_id)
    food = await session.get(FoodSource, m.food_source_id)
    if ing is None or food is None:
        raise not_found("Mapping")
    return s.MappingOut(
        id=m.id,
        ingredient_id=m.ingredient_id,
        ingredient_name=ing.canonical_name,
        food_source_id=m.food_source_id,
        food_description=food.description,
        provider=food.provider,
        data_version=food.data_version,
        food_state=m.food_state,
        confidence=_dec(m.confidence),
        method=m.method,
        review_status=m.review_status,
        review_note=m.review_note,
        reviewed_by=m.reviewed_by,
        reviewed_at=m.reviewed_at,
        supersedes_id=m.supersedes_id,
    )


async def _food_matching_state(session: AsyncSession, food_id: uuid.UUID, state: str) -> FoodSource:
    food = await session.get(FoodSource, food_id)
    if food is None:
        raise not_found("Food")
    if food.food_state != state:
        raise ApiError(
            422,
            "food_state_mismatch",
            "Raw and cooked states must match",
            f"The ingredient state is {state}; the food is {food.food_state}.",
        )
    return food


async def _current_reviewed(
    session: AsyncSession, ingredient_id: uuid.UUID, state: str
) -> IngredientFoodMapping | None:
    return (
        await session.execute(
            select(IngredientFoodMapping)
            .where(
                IngredientFoodMapping.ingredient_id == ingredient_id,
                IngredientFoodMapping.food_state == state,
                IngredientFoodMapping.review_status == "reviewed",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()


async def approve_mapping(
    session: AsyncSession, mapping: IngredientFoodMapping, reviewer: uuid.UUID, note: str | None
) -> IngredientFoodMapping:
    if mapping.review_status != "proposed":
        raise conflict("mapping_not_proposed", "Only proposed mappings can be approved")
    await _food_matching_state(session, mapping.food_source_id, mapping.food_state)
    previous = await _current_reviewed(session, mapping.ingredient_id, mapping.food_state)
    if previous is not None:
        previous.review_status = "superseded"
        await session.flush()
        mapping.supersedes_id = previous.id
    mapping.review_status = "reviewed"
    mapping.reviewed_by = reviewer
    mapping.reviewed_at = utcnow()
    mapping.review_note = note
    await session.flush()
    return mapping


async def repoint_mapping(
    session: AsyncSession, mapping: IngredientFoodMapping, food_id: uuid.UUID, reviewer: uuid.UUID, note: str
) -> IngredientFoodMapping:
    """Supersede a reviewed mapping with a new one. The old row keeps its food (T52)."""
    if mapping.review_status != "reviewed":
        raise conflict("mapping_not_reviewed", "Only the current reviewed mapping can be re-pointed")
    if mapping.food_source_id == food_id:
        raise conflict("mapping_unchanged", "The mapping already points at this food")
    await _food_matching_state(session, food_id, mapping.food_state)
    mapping.review_status = "superseded"
    await session.flush()
    new = IngredientFoodMapping(
        ingredient_id=mapping.ingredient_id,
        food_source_id=food_id,
        food_state=mapping.food_state,
        confidence=Decimal("1.00"),
        method="manual_repoint",
        review_status="reviewed",
        reviewed_by=reviewer,
        reviewed_at=utcnow(),
        review_note=note,
        supersedes_id=mapping.id,
    )
    session.add(new)
    await session.flush()
    return new
