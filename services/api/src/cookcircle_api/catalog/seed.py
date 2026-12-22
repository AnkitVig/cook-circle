"""Development seed for the starter catalog (E03; D-100..D-103).

Idempotent upsert by slug, run with the schema-owner connection from the CLI. It refuses to
run in staging or production. Seeded recipes are `published` (trust tier 3) so the app and the
recommender can use them locally, but their versions stay `review_state = 'draft'` and are
labelled "draft, not yet reviewed" (D-100). Production publishing goes through the staff
publish gate (FR-12).
"""

import os
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine

import cookcircle_api.models  # noqa: F401  (full metadata: catalog FKs reference identity tables)
from cookcircle_api.catalog import seed_data as sd
from cookcircle_api.catalog.importers import cnf
from cookcircle_api.catalog.models import (
    ContentRights,
    Ingredient,
    IngredientAlias,
    IngredientAllergen,
    Recipe,
    RecipeIngredient,
    RecipeVersion,
    UnitConversion,
)
from cookcircle_api.common.ops import utcnow
from cookcircle_api.nutrition.engine import compute_version_snapshot
from cookcircle_api.settings import get_settings

DEV_REVIEW_NOTE = "dev-seed"
SEED_METHOD = "cnf_curated_term"
BASE_CONFIDENCE = Decimal("0.90")


class SeedRefused(RuntimeError):
    pass


@dataclass
class SeedReport:
    ingredients: int = 0
    aliases: int = 0
    recipes: int = 0
    conversions: int = 0
    import_counts: dict[str, object] | None = None
    proposed: int = 0
    approved: int = 0
    snapshots: dict[str, str] = field(default_factory=dict)


def normalize_alias(alias: str) -> str:
    return " ".join(alias.strip().lower().split())


def _env_file_sets_environment() -> bool:
    env_file = Path(".env")
    return env_file.is_file() and any(
        line.strip().startswith("ENVIRONMENT=") for line in env_file.read_text().splitlines()
    )


def _check_environment(dev_approve: bool) -> None:
    # Fail closed: the target environment must be stated explicitly, never inferred from the
    # settings default, so a seed can't run against staging/production by accident (review item 5).
    if not os.environ.get("ENVIRONMENT") and not _env_file_sets_environment():
        raise SeedRefused("set ENVIRONMENT explicitly (local, test or dev) before seeding")
    env = get_settings().environment
    if env in ("staging", "production"):
        raise SeedRefused(f"seed refuses to run in {env}: publish through the staff workflow instead")
    if dev_approve and env not in ("local", "test"):
        raise SeedRefused("--dev-approve-mappings is only allowed in local or test")


async def _rights(session: AsyncSession) -> uuid.UUID:
    existing = (
        await session.execute(
            select(ContentRights).where(
                ContentRights.owner == sd.RIGHTS["owner"],
                ContentRights.license_type == sd.RIGHTS["license_type"],
                ContentRights.source_url.is_(None),
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = ContentRights(**sd.RIGHTS)
        session.add(existing)
        await session.flush()
    else:
        for key, value in sd.RIGHTS.items():
            if getattr(existing, key) != value:
                setattr(existing, key, value)
    return existing.id


def _assign(obj: object, **values: object) -> None:
    """Set only changed attributes so a re-run issues no UPDATEs."""
    for key, value in values.items():
        if getattr(obj, key) != value:
            setattr(obj, key, value)


async def seed_ingredients(session: AsyncSession, report: SeedReport) -> dict[str, uuid.UUID]:
    by_slug = {
        i.slug: i
        for i in (
            await session.execute(select(Ingredient).where(Ingredient.slug.in_(sd.INGREDIENT_SLUGS)))
        ).scalars()
    }
    for item in sd.INGREDIENTS:
        row = by_slug.get(item.slug)
        if row is None:
            row = Ingredient(slug=item.slug)
            session.add(row)
            by_slug[item.slug] = row
        _assign(
            row,
            canonical_name=item.name,
            food_state="raw",
            category=item.category,
            emoji=item.emoji,
            default_unit=item.default_unit,
            is_staple=item.staple,
            cuisines=list(item.cuisines),
            diet_tags=list(item.diet_tags),
            use_soon_days=sd.USE_SOON_DAYS.get(item.slug),
            # Identity, aliases and allergens are editorially set (D-101); nutrition mappings
            # and recipe versions stay unreviewed.
            review_status="reviewed",
        )
    await session.flush()
    report.ingredients = len(sd.INGREDIENTS)
    ids = {slug: row.id for slug, row in by_slug.items()}

    aliases = {
        (a.normalized_alias, a.locale): a for a in (await session.execute(select(IngredientAlias))).scalars()
    }
    allergens = {
        (a.ingredient_id, a.allergen_code): a
        for a in (
            await session.execute(
                select(IngredientAllergen).where(IngredientAllergen.ingredient_id.in_(ids.values()))
            )
        ).scalars()
    }
    conversions = {
        (c.ingredient_id, c.from_unit, c.food_state): c
        for c in (
            await session.execute(
                select(UnitConversion).where(UnitConversion.ingredient_id.in_(ids.values()))
            )
        ).scalars()
    }
    for item in sd.INGREDIENTS:
        iid = ids[item.slug]
        for alias in item.aliases:
            key = (normalize_alias(alias), "en")
            if key in aliases:
                _assign(aliases[key], ingredient_id=iid, alias=alias)
            else:
                aliases[key] = IngredientAlias(
                    ingredient_id=iid, locale="en", alias=alias, normalized_alias=key[0]
                )
                session.add(aliases[key])
            report.aliases += 1
        for code in item.allergens:
            if (iid, code) in allergens:
                _assign(allergens[(iid, code)], status="contains")
            else:
                session.add(
                    IngredientAllergen(
                        ingredient_id=iid, allergen_code=code, status="contains", source="editor:starter-seed"
                    )
                )
        for conv in sd.CONVERSIONS.get(item.slug, ()):
            ckey = (iid, conv.unit, "raw")
            if ckey in conversions:
                _assign(
                    conversions[ckey],
                    grams=conv.grams,
                    edible_fraction=conv.edible_fraction,
                    source=sd.EDITORIAL_SOURCE,
                )
            else:
                session.add(
                    UnitConversion(
                        ingredient_id=iid,
                        from_unit=conv.unit,
                        grams=conv.grams,
                        edible_fraction=conv.edible_fraction,
                        food_state="raw",
                        source=sd.EDITORIAL_SOURCE,
                    )
                )
            report.conversions += 1
    await session.flush()
    return ids


async def seed_recipes(
    session: AsyncSession, ingredient_ids: dict[str, uuid.UUID], rights_id: uuid.UUID, report: SeedReport
) -> list[uuid.UUID]:
    version_ids = []
    for item in sd.RECIPES:
        recipe = (await session.execute(select(Recipe).where(Recipe.slug == item.slug))).scalar_one_or_none()
        if recipe is None:
            recipe = Recipe(slug=item.slug, owner_type="catalog", trust_tier=3, status="published")
            recipe.published_at = utcnow()
            session.add(recipe)
            await session.flush()
        version = (
            (
                await session.execute(
                    select(RecipeVersion)
                    .where(RecipeVersion.recipe_id == recipe.id)
                    .order_by(RecipeVersion.version_number)
                )
            )
            .scalars()
            .first()
        )
        if version is None:
            version = RecipeVersion(recipe_id=recipe.id, version_number=1, review_state="draft")
            session.add(version)
        if version.review_state != "draft" or version.published_at is not None:
            # Reviewed or gate-published content is never overwritten by the dev seed.
            version_ids.append(version.id)
            continue
        _assign(
            version,
            title=item.title,
            summary=None,
            emoji=item.emoji,
            cuisine=item.cuisine,
            meal_types=list(item.meal_types),
            categories=list(item.categories),
            steps=list(item.steps),
            yield_servings=item.servings,
            time_minutes=item.minutes,
            spice=item.spice,
            rights_id=rights_id,
            nutrition_assumptions=list(item.assumptions),
        )
        await session.flush()
        wanted = [
            (n, ingredient_ids[line.ingredient], line.amount, line.unit)
            for n, line in enumerate(item.ingredients)
        ]
        current_rows = (
            (
                await session.execute(
                    select(RecipeIngredient)
                    .where(RecipeIngredient.recipe_version_id == version.id)
                    .order_by(RecipeIngredient.position)
                )
            )
            .scalars()
            .all()
        )
        current = [(r.position, r.ingredient_id, r.amount, r.unit) for r in current_rows]
        if current != wanted:
            for row in current_rows:
                await session.delete(row)
            await session.flush()
            for position, iid, amount, unit in wanted:
                session.add(
                    RecipeIngredient(
                        recipe_version_id=version.id,
                        position=position,
                        ingredient_id=iid,
                        amount=amount,
                        unit=unit,
                    )
                )
        _assign(recipe, current_version_id=version.id, status="published", trust_tier=3)
        await session.flush()
        version_ids.append(version.id)
        report.recipes += 1
    return version_ids


async def propose_mappings(conn: AsyncConnection, release: str = cnf.DEFAULT_RELEASE) -> int:
    """Insert `proposed` mappings from the curated CNF terms; never marks anything reviewed."""
    proposed = 0
    ingredients = {
        r.slug: (r.id, r.food_state)
        for r in (
            await conn.execute(
                text("select id, slug, food_state from app.ingredients where slug = any(:s)"),
                {"s": list(sd.INGREDIENT_SLUGS)},
            )
        ).all()
    }
    for slug, terms in sd.CNF_TERMS.items():
        if slug not in ingredients or not terms:
            continue
        iid, state = ingredients[slug]
        has_reviewed = (
            await conn.execute(
                text(
                    "select 1 from app.ingredient_food_mappings"
                    " where ingredient_id = :i and food_state = :s and review_status = 'reviewed'"
                ),
                {"i": iid, "s": state},
            )
        ).first()
        if has_reviewed:
            continue
        base = sd.PROXY_CONFIDENCE.get(slug, BASE_CONFIDENCE)
        for rank, term in enumerate(terms):
            food = (
                await conn.execute(
                    text(
                        "select id from app.food_sources where provider = 'CNF' and data_version = :v"
                        " and lower(description) = lower(:t) order by external_id limit 1"
                    ),
                    {"v": release, "t": term},
                )
            ).scalar_one_or_none()
            if food is None:
                continue
            exists = (
                await conn.execute(
                    text(
                        "select 1 from app.ingredient_food_mappings where ingredient_id = :i and food_source_id = :f"
                    ),
                    {"i": iid, "f": food},
                )
            ).first()
            if not exists:
                confidence = max(Decimal("0.10"), base - Decimal("0.05") * rank)
                await conn.execute(
                    text(
                        "insert into app.ingredient_food_mappings"
                        " (ingredient_id, food_source_id, food_state, confidence, method, review_status)"
                        " values (:i, :f, :s, :c, :m, 'proposed')"
                    ),
                    {"i": iid, "f": food, "s": state, "c": confidence, "m": SEED_METHOD},
                )
                proposed += 1
            break  # one proposal per ingredient: the best curated term found
    return proposed


async def dev_approve_mappings(conn: AsyncConnection) -> int:
    """Local/test only: mark the best proposed mapping per ingredient reviewed ("dev-seed")."""
    _check_environment(dev_approve=True)
    rows = (
        await conn.execute(
            text(
                "update app.ingredient_food_mappings m set review_status = 'reviewed',"
                "   review_note = :note, reviewed_at = now()"
                " from (select distinct on (p.ingredient_id, p.food_state) p.id"
                "       from app.ingredient_food_mappings p"
                "       join app.ingredients i on i.id = p.ingredient_id and i.slug = any(:slugs)"
                "       join app.food_sources f on f.id = p.food_source_id and f.food_state = p.food_state"
                "       where p.review_status = 'proposed' and not exists ("
                "         select 1 from app.ingredient_food_mappings r where r.ingredient_id = p.ingredient_id"
                "           and r.food_state = p.food_state and r.review_status = 'reviewed')"
                "       order by p.ingredient_id, p.food_state, p.confidence desc, p.valid_from) best"
                " where m.id = best.id returning m.id"
            ),
            {"note": DEV_REVIEW_NOTE, "slugs": list(sd.INGREDIENT_SLUGS)},
        )
    ).all()
    return len(rows)


async def refresh_seed_snapshots(session: AsyncSession, version_ids: list[uuid.UUID]) -> dict[str, str]:
    """(Re)compute snapshots for seeded draft versions only; never for published-by-gate ones."""
    statuses: dict[str, str] = {}
    for vid in version_ids:
        version = await session.get(RecipeVersion, vid)
        if version is None or version.review_state != "draft" or version.published_at is not None:
            continue
        snapshot = await compute_version_snapshot(session, vid)
        if version.nutrition_snapshot != snapshot:
            version.nutrition_snapshot = snapshot
        recipe = await session.get(Recipe, version.recipe_id)
        statuses[recipe.slug if recipe else str(vid)] = snapshot["status"]
    await session.flush()
    return statuses


async def run_seed(
    database_url: str,
    *,
    cnf_path: Path | None = None,
    dev_approve: bool = False,
    release: str = cnf.DEFAULT_RELEASE,
) -> SeedReport:
    _check_environment(dev_approve)
    report = SeedReport()
    engine = create_async_engine(database_url)
    try:
        if cnf_path is not None:
            async with engine.begin() as conn:
                report.import_counts = (await cnf.import_cnf(conn, cnf_path, release=release)).as_dict()
        async with engine.connect() as conn, conn.begin():
            session = AsyncSession(bind=conn, expire_on_commit=False)
            rights_id = await _rights(session)
            ids = await seed_ingredients(session, report)
            version_ids = await seed_recipes(session, ids, rights_id, report)
            await session.flush()
            if cnf_path is not None:
                report.proposed = await propose_mappings(conn, release)
            if dev_approve:
                report.approved = await dev_approve_mappings(conn)
            report.snapshots = await refresh_seed_snapshots(session, version_ids)
            await session.flush()
            await session.close()
    finally:
        await engine.dispose()
    return report
