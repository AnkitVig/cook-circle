"""User-generated recipes API (E13-T01, E13-T02), behind `ugc.recipes.enabled` (D-090)."""

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.ops import enqueue
from cookcircle_api.social.common import SocialWrite, UgcOn, ensure_can_post, my_profile
from cookcircle_api.ugc import schemas as s
from cookcircle_api.ugc import service
from cookcircle_api.ugc.parser import parse_line

router = APIRouter(prefix="/v1/ugc", tags=["ugc"], dependencies=[UgcOn])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]


@router.post("/ingredient-lines/parse", operation_id="parseIngredientLines")
async def parse_lines(ctx: CtxDep, body: s.ParseIn) -> list[s.ParsedLineOut]:
    """Preview how lines map to catalog ingredients. Below 0.8 confidence needs confirmation."""
    return [service.parsed_out(await parse_line(ctx.session, line[:200])) for line in body.lines]


@router.post(
    "/recipes",
    operation_id="createUserRecipe",
    status_code=201,
    response_model=s.RecipeOut,
    dependencies=[SocialWrite],
)
async def create_recipe(
    ctx: CtxDep, body: s.RecipeIn, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """New recipes start at Tier 0: private to your household."""

    async def handler() -> tuple[int, Any]:
        recipe_id = await service.create(ctx, body)
        return 201, await service.recipe_out(ctx, recipe_id)

    return await run_idempotent(
        ctx.session, ctx.user_id, "ugc.recipe", idempotency_key, body.model_dump(mode="json"), handler
    )


@router.get("/recipes", operation_id="listMyUserRecipes")
async def list_my_recipes(ctx: CtxDep) -> list[s.RecipeSummaryOut]:
    rows = (
        await ctx.session.execute(
            text(
                "select r.id, v.title, r.trust_tier, r.status, coalesce(st.nutrition_status, 'incomplete') as ns"
                " from app.recipes r join app.recipe_versions v on v.id = r.current_version_id"
                " left join app.ugc_recipe_state st on st.recipe_id = r.id"
                " where r.owner_type = 'user' and r.author_id = :me and r.status <> 'withdrawn'"
                " order by r.created_at desc"
            ),
            {"me": ctx.user_id},
        )
    ).all()
    return [
        s.RecipeSummaryOut(
            id=r.id, title=r.title, trust_tier=r.trust_tier, status=r.status, nutrition_status=r.ns
        )
        for r in rows
    ]


@router.get("/recipes/{recipe_id}", operation_id="getUserRecipe")
async def get_recipe(ctx: CtxDep, recipe_id: uuid.UUID) -> s.RecipeOut:
    return await service.recipe_out(ctx, recipe_id)


@router.put("/recipes/{recipe_id}", operation_id="updateUserRecipe")
async def update_recipe(ctx: CtxDep, recipe_id: uuid.UUID, body: s.RecipeIn) -> s.RecipeOut:
    row = await service.own_recipe(ctx, recipe_id)
    await service.update(ctx, recipe_id, body)
    if row.trust_tier == 2:
        # Public text changed: run the near-duplicate and text checks again (the tier stays).
        await _queue_checks(ctx, recipe_id, 2)
    return await service.recipe_out(ctx, recipe_id)


@router.delete("/recipes/{recipe_id}", operation_id="deleteUserRecipe", status_code=204)
async def delete_recipe(ctx: CtxDep, recipe_id: uuid.UUID) -> Response:
    """Removed from every surface now; remixes keep "Original recipe removed"."""
    await service.own_recipe(ctx, recipe_id)
    await ctx.session.execute(
        text("update app.recipes set status = 'withdrawn', withdrawn_at = now() where id = :r"),
        {"r": recipe_id},
    )
    return Response(status_code=204)


@router.post("/recipes/{recipe_id}/lines/{line_id}/confirm", operation_id="confirmIngredientLine")
async def confirm_line(
    ctx: CtxDep, recipe_id: uuid.UUID, line_id: uuid.UUID, body: s.ConfirmLineIn
) -> s.RecipeOut:
    row = await service.own_recipe(ctx, recipe_id)
    line = (
        await ctx.session.execute(
            text(
                "select id, position, original_text, amount, unit, preparation_note from app.ugc_recipe_lines"
                " where id = :l and recipe_version_id = :v"
            ),
            {"l": line_id, "v": row.current_version_id},
        )
    ).first()
    if line is None:
        raise ApiError(404, "not_found", "Ingredient line not found")
    ingredient = (
        await ctx.session.execute(
            text("select default_unit from app.ingredients where id = :i and review_status = 'reviewed'"),
            {"i": body.ingredient_id},
        )
    ).first()
    if ingredient is None:
        raise ApiError(422, "unknown_ingredient", "Pick an ingredient from the list")
    amount = body.amount if body.amount is not None else line.amount
    unit = body.unit or line.unit or ingredient.default_unit
    await ctx.session.execute(
        text(
            "update app.ugc_recipe_lines set ingredient_id = :i, amount = :a, unit = :u, confidence = 1,"
            " status = 'confirmed' where id = :l"
        ),
        {"i": body.ingredient_id, "a": amount, "u": unit, "l": line_id},
    )
    await ctx.session.execute(
        text("delete from app.recipe_ingredients where recipe_version_id = :v and position = :p"),
        {"v": row.current_version_id, "p": line.position},
    )

    await service.insert_ingredient_row(
        ctx.session,
        row.current_version_id,
        line.position,
        ingredient_id=body.ingredient_id,
        amount=amount,
        unit=unit,
        note=line.preparation_note,
        original_text=line.original_text,
        confidence=Decimal(1),
    )
    await service.refresh_nutrition(ctx.session, recipe_id, row.current_version_id)
    return await service.recipe_out(ctx, recipe_id)


async def _queue_checks(ctx: CtxDep, recipe_id: uuid.UUID, tier: int) -> None:
    await ctx.session.execute(
        text(
            "update app.ugc_recipe_state set requested_tier = :t, check_status = 'pending',"
            " check_results = '{}'::jsonb, updated_at = now() where recipe_id = :r"
        ),
        {"t": tier, "r": recipe_id},
    )
    await enqueue(
        ctx.session, "ugc.tier_check", {"recipe_id": str(recipe_id)}, dedupe_key=f"tier:{uuid.uuid4()}"
    )


@router.put("/recipes/{recipe_id}/tier", operation_id="setUserRecipeTier")
async def set_tier(ctx: CtxDep, recipe_id: uuid.UUID, body: s.TierIn) -> s.RecipeOut:
    """0 private · 1 followers · 2 public after automated checks · 3 staff review only."""
    row = await service.own_recipe(ctx, recipe_id)
    if body.tier == 3:
        raise ApiError(403, "staff_review_required", "Featured recipes are chosen by our reviewers")
    if body.tier >= 1:
        if row.held:
            raise ApiError(409, "under_review", "This recipe is hidden while we review a notice about it")
        await my_profile(ctx.session, ctx.user_id)
        await ensure_can_post(ctx.session, ctx.user_id)
    if body.tier == 0:
        await ctx.session.execute(
            text("update app.recipes set trust_tier = 0, status = 'draft' where id = :r"), {"r": recipe_id}
        )
        await ctx.session.execute(
            text(
                "update app.ugc_recipe_state set requested_tier = null, check_status = 'none', updated_at = now()"
                " where recipe_id = :r"
            ),
            {"r": recipe_id},
        )
    elif body.tier == 1:
        await ctx.session.execute(
            text(
                "update app.recipes set trust_tier = 1, status = 'published',"
                " published_at = coalesce(published_at, now()) where id = :r"
            ),
            {"r": recipe_id},
        )
        await ctx.session.execute(
            text(
                "update app.ugc_recipe_state set requested_tier = 1, check_status = 'none', updated_at = now()"
                " where recipe_id = :r"
            ),
            {"r": recipe_id},
        )
    else:
        failed = await service.tier_blockers(ctx.session, recipe_id, row.current_version_id)
        if failed:
            raise ApiError(
                422,
                "tier_checks_failed",
                "This recipe isn't ready to be public yet",
                extra={"failed": failed},
            )
        await _queue_checks(ctx, recipe_id, 2)
    return await service.recipe_out(ctx, recipe_id)


@router.post(
    "/recipes/{recipe_id}/remix",
    operation_id="remixUserRecipe",
    status_code=201,
    response_model=s.RecipeOut,
    dependencies=[SocialWrite],
)
async def remix(ctx: CtxDep, recipe_id: uuid.UUID, idempotency_key: IdempotencyKey = None) -> JSONResponse:
    """Copy a community recipe into your own private draft, with attribution."""
    src = (
        await ctx.session.execute(
            text(
                "select r.id, r.owner_type, r.status, r.trust_tier, v.id as version_id, v.title, v.summary,"
                " v.cuisine, v.meal_types, v.steps, v.yield_servings, v.time_minutes"
                " from app.recipes r join app.recipe_versions v on v.id = r.current_version_id where r.id = :r"
            ),
            {"r": recipe_id},
        )
    ).first()
    if src is None:
        raise ApiError(404, "not_found", "Recipe not found")
    if src.owner_type != "user" or src.status != "published" or src.trust_tier < 1:
        raise ApiError(422, "remix_not_allowed", "Only shared community recipes can be remixed")
    lines = (
        (
            await ctx.session.execute(
                text(
                    "select original_text from app.ugc_recipe_lines where recipe_version_id = :v order by position"
                ),
                {"v": src.version_id},
            )
        )
        .scalars()
        .all()
    )
    body = s.RecipeIn(
        title=src.title,
        summary=src.summary,
        cuisine=src.cuisine,
        meal_types=list(src.meal_types or [])[:6],
        steps=list(src.steps or []),
        yield_servings=src.yield_servings,
        time_minutes=src.time_minutes,
        ingredient_lines=list(lines),
    )

    async def handler() -> tuple[int, Any]:
        new_id = await service.create(ctx, body, remixed_from=src.id)
        return 201, await service.recipe_out(ctx, new_id)

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"ugc.remix:{recipe_id}",
        idempotency_key,
        {"source": str(recipe_id)},
        handler,
    )
