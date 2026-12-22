"""Load the engine's inputs from Postgres (all reads go through RLS as the caller)."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.identity.service import EffectivePrefs, current_consents, current_targets
from cookcircle_api.recommendations import engine as e

CATALOG_CACHE_SECONDS = 60.0
_catalog_cache: dict[str, tuple[float, str, e.World]] = {}


def _nutrition(snapshot: dict[str, Any] | None) -> e.Nutrition | None:
    if not snapshot or snapshot.get("status") == "unknown":
        return None
    nutrients = snapshot.get("nutrients") or {}

    def val(code: str) -> Decimal | None:
        item = nutrients.get(code)
        return Decimal(str(item["value"])) if item and item.get("value") is not None else None

    return e.Nutrition(
        kcal=val("energy_kcal"), protein_g=val("protein_g"), carb_g=val("carb_g"), fat_g=val("fat_g")
    )


async def catalog_version(session: AsyncSession) -> str:
    row = (
        await session.execute(
            text(
                "select count(*) as n, coalesce(max(greatest(published_at, withdrawn_at, created_at)), now()) as ts"
                " from app.recipes where owner_type = 'catalog' or trust_tier = 3"
            )
        )
    ).one()
    return f"{row.n}:{row.ts.isoformat()}"


async def _load_docs(
    session: AsyncSession, where: str, params: dict[str, Any]
) -> tuple[list[e.RecipeDoc], set[uuid.UUID]]:
    versions = (
        await session.execute(
            text(
                "select r.id as recipe_id, r.slug, r.published_at, v.id as version_id, v.title, v.emoji, v.cuisine,"
                " v.meal_types, v.categories, v.time_minutes, v.yield_servings, v.spice, v.nutrition_snapshot,"
                " v.review_state"
                " from app.recipes r join app.recipe_versions v on v.id = r.current_version_id"
                f" where {where}"
            ),
            params,
        )
    ).all()
    if not versions:
        return [], set()
    lines = (
        await session.execute(
            text(
                "select recipe_version_id, ingredient_id, amount, unit, optional from app.recipe_ingredients"
                " where recipe_version_id = any(:ids) order by recipe_version_id, position"
            ),
            {"ids": [v.version_id for v in versions]},
        )
    ).all()
    by_version: dict[uuid.UUID, list[e.RecipeLine]] = defaultdict(list)
    ingredient_ids: set[uuid.UUID] = set()
    for line in lines:
        by_version[line.recipe_version_id].append(
            e.RecipeLine(line.ingredient_id, line.amount, line.unit, line.optional)
        )
        ingredient_ids.add(line.ingredient_id)
    docs = [
        e.RecipeDoc(
            recipe_id=v.recipe_id,
            version_id=v.version_id,
            slug=v.slug,
            title=v.title,
            emoji=v.emoji,
            cuisine=v.cuisine,
            meal_types=frozenset(v.meal_types or ()),
            categories=frozenset(v.categories or ()),
            minutes=v.time_minutes,
            servings=v.yield_servings,
            spice=v.spice,
            lines=tuple(by_version[v.version_id]),
            nutrition=_nutrition(v.nutrition_snapshot),
            published_at=v.published_at,
            review_state=v.review_state,
        )
        for v in versions
    ]
    return docs, ingredient_ids


async def _load_ingredients(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, e.IngredientInfo]:
    if not ids:
        return {}
    rows = (
        await session.execute(
            text(
                "select id, canonical_name, category, is_staple, diet_tags from app.ingredients where id = any(:ids)"
            ),
            {"ids": list(ids)},
        )
    ).all()
    allergens: dict[uuid.UUID, dict[str, str]] = defaultdict(dict)
    for a in (
        await session.execute(
            text(
                "select ingredient_id, allergen_code, status from app.ingredient_allergens where ingredient_id = any(:ids)"
            ),
            {"ids": list(ids)},
        )
    ).all():
        allergens[a.ingredient_id][a.allergen_code] = a.status
    return {
        r.id: e.IngredientInfo(
            id=r.id,
            name=r.canonical_name,
            category=r.category,
            is_staple=r.is_staple,
            diet_tags=frozenset(r.diet_tags or ()),
            allergens=dict(allergens[r.id]),
        )
        for r in rows
    }


async def load_world(session: AsyncSession, household_id: uuid.UUID, country: str) -> tuple[e.World, str]:
    """Published Tier 3 catalog (cached, same for everyone) + this household's private recipes."""
    version = await catalog_version(session)
    cached = _catalog_cache.get(country)
    if cached and cached[1] == version and time.monotonic() - cached[0] < CATALOG_CACHE_SECONDS:
        world = cached[2]
    else:
        # Only Tier 3 is recommendable: staff-reviewed catalog recipes and staff-featured community
        # recipes (gap 10, T31). Tiers 1-2 never enter recommendations.
        docs, ing_ids = await _load_docs(session, "r.status = 'published' and r.trust_tier = 3", {})
        ingredients = await _load_ingredients(session, ing_ids)
        popularity = {
            r.recipe_id: e.Popularity(
                impressions=r.impressions,
                cooks=r.cooks,
                saves=r.saves,
                trending_score=float(r.trending_score),
                distinct_households_7d=r.distinct_households_7d,
            )
            for r in (
                await session.execute(
                    text("select * from app.recipe_stats where country = :c"), {"c": country}
                )
            ).all()
        }
        similarity: dict[uuid.UUID, list[tuple[uuid.UUID, float]]] = defaultdict(list)
        for r in (
            await session.execute(
                text(
                    "select recipe_id, neighbour_id, score from app.recipe_similarity order by recipe_id, score desc"
                )
            )
        ).all():
            similarity[r.recipe_id].append((r.neighbour_id, float(r.score)))
        world = e.World(
            recipes=docs, ingredients=ingredients, popularity=popularity, similarity=dict(similarity)
        )
        _catalog_cache[country] = (time.monotonic(), version, world)

    # The household's own private recipes join the candidate pool for this household only.
    own, own_ing = await _load_docs(
        session, "r.household_id = :h and r.trust_tier = 0 and r.status <> 'withdrawn'", {"h": household_id}
    )
    if not own:
        return world, version
    extra = await _load_ingredients(session, own_ing - set(world.ingredients))
    return (
        e.World(
            recipes=world.recipes + own,
            ingredients={**world.ingredients, **extra},
            popularity=world.popularity,
            similarity=world.similarity,
        ),
        version,
    )


def reset_catalog_cache() -> None:
    _catalog_cache.clear()


async def load_pantry(
    session: AsyncSession, household_id: uuid.UUID, today: datetime
) -> tuple[list[e.PantryEntry], int]:
    rows = (
        await session.execute(
            text(
                "select l.ingredient_id, l.quantity, l.unit, l.presence_state, l.label_date, l.created_at,"
                " i.use_soon_days from app.pantry_lots l join app.ingredients i on i.id = l.ingredient_id"
                " where l.household_id = :h and l.presence_state <> 'empty'"
            ),
            {"h": household_id},
        )
    ).all()
    revision = (
        await session.execute(
            text("select pantry_revision from app.households where id = :h"), {"h": household_id}
        )
    ).scalar_one()
    merged: dict[uuid.UUID, dict[str, Any]] = {}
    for r in rows:
        soon = False
        if r.label_date is not None and r.label_date <= (today + timedelta(days=3)).date():
            soon = True
        if r.use_soon_days is not None and r.created_at + timedelta(days=r.use_soon_days - 2) <= today:
            soon = True
        current = merged.get(r.ingredient_id)
        if current is None:
            merged[r.ingredient_id] = {"q": r.quantity, "unit": r.unit, "soon": soon}
            continue
        # Several lots: sum only when every amount is known and units agree; otherwise unknown.
        if current["q"] is not None and r.quantity is not None and current["unit"] == r.unit:
            current["q"] = current["q"] + r.quantity
        else:
            current["q"] = None
        current["soon"] = current["soon"] or soon
    entries = [e.PantryEntry(k, v["q"], v["unit"], v["soon"]) for k, v in merged.items()]
    return entries, revision


async def load_signals(
    session: AsyncSession, user_id: uuid.UUID, household_id: uuid.UUID, local_midnight: datetime
) -> e.Signals:
    now = datetime.now(UTC)
    taste: dict[tuple[str, str], float] = {}
    for r in (
        await session.execute(
            text("select dimension, key, weight, updated_at from app.taste_profiles where household_id = :h"),
            {"h": household_id},
        )
    ).all():
        days = max(0.0, (now - r.updated_at).total_seconds() / 86400)
        taste[(r.dimension, r.key)] = e.decay(float(r.weight), days)
    recent = [
        (r.recipe_id, max(0.0, (now - r.cooked_at).total_seconds() / 86400))
        for r in (
            await session.execute(
                text(
                    "select distinct on (v.recipe_id) v.recipe_id, c.cooked_at from app.cook_events c"
                    " join app.recipe_versions v on v.id = c.recipe_version_id"
                    " where c.household_id = :h and c.status = 'confirmed' and c.cooked_at > now() - interval '60 days'"
                    " order by v.recipe_id, c.cooked_at desc"
                ),
                {"h": household_id},
            )
        ).all()
    ]
    recent.sort(key=lambda x: x[1])
    shown = {
        r.recipe_id: r.n
        for r in (
            await session.execute(
                text(
                    "select i.recipe_id, count(*) as n from app.recommendation_impressions i"
                    " where i.user_id = :u and i.shown_at > now() - interval '3 days' and i.row_key = 'today'"
                    " and not exists (select 1 from app.recommendation_feedback f where f.user_id = :u"
                    "   and f.recipe_id = i.recipe_id and f.action in ('open','save','cook')"
                    "   and f.created_at > now() - interval '3 days')"
                    " group by i.recipe_id"
                ),
                {"u": user_id},
            )
        ).all()
    }
    hidden = set(
        (
            await session.execute(
                text("select recipe_id from app.recipe_hides where user_id = :u"), {"u": user_id}
            )
        )
        .scalars()
        .all()
    )
    skipped = set(
        (
            await session.execute(
                text(
                    "select recipe_id from app.recommendation_feedback where user_id = :u and action = 'skip'"
                    " and created_at >= :midnight"
                    " and not exists (select 1 from app.recommendation_feedback u2 where u2.reverses_id ="
                    " app.recommendation_feedback.id)"
                ),
                {"u": user_id, "midnight": local_midnight},
            )
        )
        .scalars()
        .all()
    )
    saved = set(
        (
            await session.execute(
                text("select recipe_id from app.saved_recipes where user_id = :u"), {"u": user_id}
            )
        )
        .scalars()
        .all()
    )
    return e.Signals(
        taste=taste,
        recent_cooks=recent,
        shown_recently=shown,
        hidden=hidden,
        skipped_today=skipped,
        saved=saved,
    )


async def load_profile_basics(session: AsyncSession, user_id: uuid.UUID) -> tuple[str, ZoneInfo]:
    row = (
        await session.execute(
            text("select country, time_zone from app.profiles where id = :u"), {"u": user_id}
        )
    ).one()
    try:
        tz = ZoneInfo(row.time_zone)
    except (KeyError, ValueError):
        tz = ZoneInfo("America/Toronto")
    return row.country, tz


async def build_context(
    session: AsyncSession,
    user_id: uuid.UUID,
    prefs: EffectivePrefs,
    *,
    now_local: datetime,
    mode: e.Mode,
    servings: int,
    time_available: int | None,
    meal_type: str | None,
    cuisine: str | None,
    country: str,
    exploration_enabled: bool,
) -> e.UserContext:
    consents = await current_consents(session, user_id)
    targets_row = await current_targets(session, user_id)
    targets = e.Targets()
    if targets_row is not None:
        targets = e.Targets(mode=targets_row.mode, kcal=targets_row.kcal, protein_g=targets_row.protein_g)  # type: ignore[arg-type]
    return e.UserContext(
        now=now_local,
        mode=mode,
        diet_pattern=prefs.diet_pattern,
        exclusions=prefs.exclusions | prefs.household_exclusions,
        allergens=prefs.allergens | prefs.household_allergens,
        disliked=prefs.disliked_ingredient_ids,
        cuisines=prefs.cuisines,
        spice_level=prefs.spice_level,
        servings=servings,
        time_available=time_available,
        meal_type=meal_type,
        cuisine_filter=cuisine,
        targets=targets,
        personalization=consents.get("personalization", False),
        exploration=exploration_enabled,
        country=country,
    )
