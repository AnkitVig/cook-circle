"""User recipes: authoring, nutrition status, trust tiers and remixes (E13-T01, E13-T02; gap 10).

| Tier | Visible to | Nutrition label | Recommendable | How |
| --- | --- | --- | --- | --- |
| 0 | Author's household | "Your estimate" | Household only | Default |
| 1 | Followers | "Community estimate, unreviewed" | No | Author choice |
| 2 | Everyone | "Community estimate, unreviewed" | No | Author choice + automated checks |
| 3 | Everyone | "Reviewed estimate" | Yes | Staff review only |

Visibility is enforced by `app.can_view_recipe` (migration 0011); the recommender loads only
catalog Tier 3 plus the household's own Tier 0 recipes (T31).
"""

import json
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.auth.deps import Ctx
from cookcircle_api.common.errors import ApiError
from cookcircle_api.moderation.service import flag_watchlist
from cookcircle_api.nutrition.engine import compute_version_snapshot
from cookcircle_api.nutrition.rounding import CORE_CODES
from cookcircle_api.ugc import schemas as s
from cookcircle_api.ugc.parser import ParsedLine, parse_line

MAPPED = ("auto", "confirmed")
NUTRITION_LABELS = {
    0: "Your estimate",
    1: "Community estimate, unreviewed",
    2: "Community estimate, unreviewed",
    3: "Reviewed estimate",
}
VISIBILITY_LABELS = {
    0: "Private to your household",
    1: "Your followers",
    2: "Everyone in the community",
    3: "Featured",
}
INCOMPLETE_LABEL = "Nutrition incomplete"
REMOVED_LABEL = "Original recipe removed"


def _dec(value: Decimal | None) -> str | None:
    return None if value is None else format(Decimal(value).normalize(), "f")


def parsed_out(line: ParsedLine) -> s.ParsedLineOut:
    return s.ParsedLineOut(
        original_text=line.original_text,
        ingredient=(
            s.IngredientRef(id=line.ingredient_id, name=line.ingredient_name or "")  # type: ignore[arg-type]
            if line.ingredient_id
            else None
        ),
        amount=_dec(line.amount),
        unit=line.unit,
        preparation_note=line.preparation_note,
        confidence=_dec(line.confidence) or "0",
        status=line.status,  # type: ignore[arg-type]
        needs_confirmation=line.status in ("needs_confirmation", "unmapped"),
    )


async def _check_hero(ctx: Ctx, media_id: uuid.UUID | None) -> None:
    if media_id is None:
        return
    ok = (
        await ctx.session.execute(
            text(
                "select 1 from app.media_assets where id = :m and owner_user_id = :u and scan_state = 'published'"
            ),
            {"m": media_id, "u": ctx.user_id},
        )
    ).first()
    if ok is None:
        raise ApiError(422, "invalid_media", "Use one of your own photos that has finished processing")


async def insert_ingredient_row(
    session: AsyncSession,
    version_id: uuid.UUID,
    position: int,
    *,
    ingredient_id: Any,
    amount: Decimal | None,
    unit: str,
    note: str | None,
    original_text: str,
    confidence: Decimal,
) -> None:
    """The `recipe_ingredients` row the nutrition engine and the recommender read."""
    await session.execute(
        text(
            "insert into app.recipe_ingredients (recipe_version_id, position, ingredient_id, amount, unit,"
            " preparation_note, original_text, parse_confidence)"
            " values (:v, :p, :i, :a, :u, :n, :o, :c)"
        ),
        {
            "v": version_id,
            "p": position,
            "i": ingredient_id,
            "a": amount,
            "u": unit,
            "n": note,
            "o": original_text,
            "c": confidence,
        },
    )


async def write_version(
    session: AsyncSession, recipe_id: uuid.UUID, number: int, body: s.RecipeIn, lines: list[ParsedLine]
) -> uuid.UUID:
    version_id = uuid.uuid4()
    # Plain INSERTs: RETURNING would fail the version read policy for a row this statement adds.
    await session.execute(
        text(
            "insert into app.recipe_versions (id, recipe_id, version_number, title, summary, cuisine, meal_types,"
            " steps, yield_servings, time_minutes, hero_asset_id, review_state)"
            " values (:id, :r, :n, :t, :s, :c, :m, :st, :y, :tm, :h, 'draft')"
        ),
        {
            "id": version_id,
            "r": recipe_id,
            "n": number,
            "t": body.title.strip(),
            "s": body.summary,
            "c": body.cuisine.strip().lower(),
            "m": body.meal_types,
            "st": [step.strip() for step in body.steps if step.strip()],
            "y": body.yield_servings,
            "tm": body.time_minutes,
            "h": body.hero_media_id,
        },
    )
    for position, line in enumerate(lines):
        await session.execute(
            text(
                "insert into app.ugc_recipe_lines (recipe_version_id, position, original_text, ingredient_id,"
                " amount, unit, preparation_note, confidence, status)"
                " values (:v, :p, :o, :i, :a, :u, :n, :c, :s)"
            ),
            {
                "v": version_id,
                "p": position,
                "o": line.original_text,
                "i": line.ingredient_id,
                "a": line.amount,
                "u": line.unit,
                "n": line.preparation_note,
                "c": line.confidence,
                "s": line.status,
            },
        )
        if line.status in MAPPED:
            await insert_ingredient_row(
                session,
                version_id,
                position,
                ingredient_id=line.ingredient_id,
                amount=line.amount,
                unit=line.unit or line.default_unit or "g",
                note=line.preparation_note,
                original_text=line.original_text,
                confidence=line.confidence,
            )
    return version_id


async def refresh_nutrition(session: AsyncSession, recipe_id: uuid.UUID, version_id: uuid.UUID) -> str:
    """Complete only when every line is mapped with an amount and the engine has every macro."""
    lines = (
        await session.execute(
            text("select status, amount from app.ugc_recipe_lines where recipe_version_id = :v"),
            {"v": version_id},
        )
    ).all()
    all_mapped = bool(lines) and all(r.status in MAPPED and r.amount is not None for r in lines)
    snapshot = await compute_version_snapshot(session, version_id)
    complete = all_mapped and snapshot.get("status") == "complete"
    await session.execute(
        text("update app.recipe_versions set nutrition_snapshot = cast(:s as jsonb) where id = :v"),
        {"s": json.dumps(snapshot) if complete else None, "v": version_id},
    )
    status = "complete" if complete else "incomplete"
    await session.execute(
        text(
            "insert into app.ugc_recipe_state (recipe_id, nutrition_status) values (:r, :n)"
            " on conflict (recipe_id) do update set nutrition_status = excluded.nutrition_status, updated_at = now()"
        ),
        {"r": recipe_id, "n": status},
    )
    return status


async def _parse_all(session: AsyncSession, lines: list[str]) -> list[ParsedLine]:
    out = []
    for raw in lines:
        if raw.strip():
            out.append(await parse_line(session, raw[:200]))
    return out


async def create(ctx: Ctx, body: s.RecipeIn, remixed_from: uuid.UUID | None = None) -> uuid.UUID:
    await _check_hero(ctx, body.hero_media_id)
    parsed = await _parse_all(ctx.session, body.ingredient_lines)
    recipe_id = uuid.uuid4()
    await ctx.session.execute(
        text(
            "insert into app.recipes (id, slug, owner_type, author_id, household_id, trust_tier, status,"
            " remixed_from_id) values (:id, :slug, 'user', :me, :h, 0, 'draft', :src)"
        ),
        {
            "id": recipe_id,
            "slug": f"u-{recipe_id.hex[:20]}",
            "me": ctx.user_id,
            "h": ctx.household_id,
            "src": remixed_from,
        },
    )
    version_id = await write_version(ctx.session, recipe_id, 1, body, parsed)
    await ctx.session.execute(
        text("update app.recipes set current_version_id = :v where id = :r"),
        {"v": version_id, "r": recipe_id},
    )
    await refresh_nutrition(ctx.session, recipe_id, version_id)
    await flag_watchlist(ctx.session, "recipe", recipe_id, ctx.user_id, body.title, body.summary, *body.steps)
    return recipe_id


async def own_recipe(ctx: Ctx, recipe_id: uuid.UUID) -> Any:
    row = (
        await ctx.session.execute(
            text(
                "select r.id, r.trust_tier, r.status, r.current_version_id, r.remixed_from_id,"
                " app.is_content_held('recipe', r.id) as held,"
                " (select max(version_number) from app.recipe_versions v where v.recipe_id = r.id) as last_version"
                " from app.recipes r where r.id = :r and r.owner_type = 'user' and r.author_id = :me"
                " and r.status <> 'withdrawn' for update of r"
            ),
            {"r": recipe_id, "me": ctx.user_id},
        )
    ).first()
    if row is None:
        raise ApiError(404, "not_found", "Recipe not found")
    return row


async def update(ctx: Ctx, recipe_id: uuid.UUID, body: s.RecipeIn) -> None:
    """Edits create a new version; cooks and posts keep pointing at the version they used."""
    row = await own_recipe(ctx, recipe_id)
    await _check_hero(ctx, body.hero_media_id)
    parsed = await _parse_all(ctx.session, body.ingredient_lines)
    version_id = await write_version(ctx.session, recipe_id, (row.last_version or 0) + 1, body, parsed)
    await ctx.session.execute(
        text("update app.recipes set current_version_id = :v where id = :r"),
        {"v": version_id, "r": recipe_id},
    )
    await refresh_nutrition(ctx.session, recipe_id, version_id)
    await flag_watchlist(ctx.session, "recipe", recipe_id, ctx.user_id, body.title, body.summary, *body.steps)


async def attribution(session: AsyncSession, source_id: uuid.UUID | None) -> s.AttributionOut | None:
    if source_id is None:
        return None
    src = (
        await session.execute(
            text(
                "select r.id, v.title, p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind"
                " from app.recipes r join app.recipe_versions v on v.id = r.current_version_id"
                " left join app.public_profiles p on p.user_id = r.author_id"
                " where r.id = :r and r.status <> 'withdrawn'"
            ),
            {"r": source_id},
        )
    ).first()
    if src is None:
        return s.AttributionOut(removed=True, label=REMOVED_LABEL)
    author = None
    if src.handle:
        author = s.AuthorOut(
            handle=src.handle,
            display_name=src.display_name,
            avatar_media_id=src.avatar_media_id,
            verified_kind=src.verified_kind,
        )
    return s.AttributionOut(
        removed=False,
        label=f"Remixed from {src.title}",
        recipe_id=src.id,
        title=src.title,
        author=author,
    )


RECIPE_SQL = """
select r.id, r.author_id, r.trust_tier, r.status, r.remixed_from_id, r.created_at,
       app.is_content_held('recipe', r.id) as held,
       v.id as version_id, v.title, v.summary, v.cuisine, v.meal_types, v.steps, v.yield_servings,
       v.time_minutes, v.hero_asset_id, v.nutrition_snapshot,
       st.nutrition_status, st.check_status, st.requested_tier, st.check_results,
       p.handle::text as handle, p.display_name, p.avatar_media_id, p.verified_kind
from app.recipes r
join app.recipe_versions v on v.id = r.current_version_id
left join app.ugc_recipe_state st on st.recipe_id = r.id
left join app.public_profiles p on p.user_id = r.author_id
where r.id = :r and r.owner_type = 'user' and r.status <> 'withdrawn'
"""


async def recipe_out(ctx: Ctx, recipe_id: uuid.UUID) -> s.RecipeOut:
    r = (await ctx.session.execute(text(RECIPE_SQL), {"r": recipe_id})).first()
    if r is None:
        raise ApiError(404, "not_found", "Recipe not found")
    mine = r.author_id == ctx.user_id
    if not mine:
        blocked = (
            await ctx.session.execute(
                text("select app.is_blocked_between(:a, :me)"), {"a": r.author_id, "me": ctx.user_id}
            )
        ).scalar_one()
        if blocked:
            raise ApiError(404, "not_found", "Recipe not found")
    lines = (
        await ctx.session.execute(
            text(
                "select l.id, l.position, l.original_text, l.ingredient_id, i.canonical_name, l.amount, l.unit,"
                " l.preparation_note, l.confidence, l.status from app.ugc_recipe_lines l"
                " left join app.ingredients i on i.id = l.ingredient_id"
                " where l.recipe_version_id = :v order by l.position"
            ),
            {"v": r.version_id},
        )
    ).all()
    complete = r.nutrition_status == "complete" and r.nutrition_snapshot is not None
    nutrition = s.NutritionOut(status="incomplete", label=INCOMPLETE_LABEL)
    if complete:
        nutrients = r.nutrition_snapshot.get("nutrients") or {}
        values = {c: (nutrients.get(c) or {}).get("display") for c in CORE_CODES}
        nutrition = s.NutritionOut(status="complete", label=NUTRITION_LABELS[r.trust_tier], **values)
    author = None
    if r.handle and (r.trust_tier >= 1 or mine):
        author = s.AuthorOut(
            handle=r.handle,
            display_name=r.display_name,
            avatar_media_id=r.avatar_media_id,
            verified_kind=r.verified_kind,
        )
    checks = None
    if mine:
        results = dict(r.check_results or {})
        checks = s.ChecksOut(
            status=r.check_status or "none",
            requested_tier=r.requested_tier,
            failed=list(results.get("failed", [])),
        )
    return s.RecipeOut(
        id=r.id,
        title=r.title,
        summary=r.summary,
        cuisine=r.cuisine,
        meal_types=list(r.meal_types or []),
        steps=list(r.steps or []),
        yield_servings=r.yield_servings,
        time_minutes=r.time_minutes,
        trust_tier=r.trust_tier,
        visibility_label=VISIBILITY_LABELS[r.trust_tier],
        status=r.status,
        is_mine=mine,
        author=author,
        hero_media_id=r.hero_asset_id,
        ingredient_lines=[
            s.LineOut(
                id=x.id,
                position=x.position,
                original_text=x.original_text,
                ingredient=s.IngredientRef(id=x.ingredient_id, name=x.canonical_name)
                if x.ingredient_id
                else None,
                amount=_dec(x.amount),
                unit=x.unit,
                preparation_note=x.preparation_note,
                confidence=_dec(x.confidence) or "0",
                status=x.status,
                needs_confirmation=x.status in ("needs_confirmation", "unmapped"),
            )
            for x in lines
        ],
        nutrition=nutrition,
        remixed_from=await attribution(ctx.session, r.remixed_from_id),
        checks=checks,
        moderation_state="held_for_review" if (mine and r.held) else None,
        created_at=r.created_at,
    )


async def tier_blockers(session: AsyncSession, recipe_id: uuid.UUID, version_id: uuid.UUID) -> list[str]:
    """Synchronous Tier 2 checks; text moderation and near-duplicates run in the worker."""
    row = (
        await session.execute(
            text(
                "select coalesce(array_length(v.steps, 1), 0) as steps, v.hero_asset_id,"
                " (select count(*) from app.ugc_recipe_lines l where l.recipe_version_id = v.id"
                "   and l.status in ('auto','confirmed')) as mapped,"
                " (select m.scan_state from app.media_assets m where m.id = v.hero_asset_id) as hero_state"
                " from app.recipe_versions v where v.id = :v"
            ),
            {"v": version_id},
        )
    ).one()
    failed = []
    if row.steps < 1:
        failed.append("needs_a_step")
    if row.mapped < 1:
        failed.append("needs_a_mapped_ingredient")
    if row.hero_asset_id is not None and row.hero_state != "published":
        failed.append("media_not_clean")
    return failed
