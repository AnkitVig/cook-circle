"""Staff catalog API (FR-12, E03-T03, E03-T05).

Editors (`editor`) manage ingredients and recipes; nutrition reviewers (`nutrition_reviewer`)
manage conversions and food mappings. Every route requires an MFA-verified (aal2) staff session,
and RLS enforces the same rule in the database (D-095). Every privileged write is audited;
POST writes take an Idempotency-Key (constitution V).
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from cookcircle_api.auth.deps import Ctx, require_staff
from cookcircle_api.catalog import schemas as s
from cookcircle_api.catalog import service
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
from cookcircle_api.catalog.seed import normalize_alias
from cookcircle_api.common.errors import ApiError, conflict, not_found
from cookcircle_api.common.ops import Idempotency, audit, emit, utcnow

router = APIRouter(prefix="/v1/admin", tags=["catalog-admin"])

Editor = Annotated[Ctx, Depends(require_staff("editor"))]
Reviewer = Annotated[Ctx, Depends(require_staff("nutrition_reviewer"))]
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key")]


async def _idempotent(
    ctx: Ctx,
    scope: str,
    key: str | None,
    body: Any,
    status: int,
    run: Callable[[], Awaitable[BaseModel]],
) -> JSONResponse:
    idem = Idempotency(ctx.session, ctx.user_id, scope, key or "", body)
    replay = await idem.replay()
    if replay is not None:
        return JSONResponse(replay[1], status_code=replay[0])
    payload = jsonable_encoder(await run())
    await idem.store(status, payload)
    return JSONResponse(payload, status_code=status)


def _body(model: BaseModel | None, **extra: Any) -> dict[str, Any]:
    return {**(model.model_dump(mode="json") if model else {}), **{k: str(v) for k, v in extra.items()}}


# ---------------------------------------------------------------- ingredients


async def _ingredient(ctx: Ctx, ingredient_id: uuid.UUID) -> Ingredient:
    row = await ctx.session.get(Ingredient, ingredient_id)
    if row is None:
        raise not_found("Ingredient")
    return row


@router.post(
    "/ingredients", operation_id="adminCreateIngredient", status_code=201, response_model=s.IngredientDetail
)
async def create_ingredient(
    body: s.IngredientIn, ctx: Editor, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.IngredientDetail:
        exists = (
            await ctx.session.execute(select(Ingredient.id).where(Ingredient.slug == body.slug))
        ).first()
        if exists:
            raise conflict("slug_taken", "An ingredient with this slug exists")
        row = Ingredient(
            slug=body.slug,
            canonical_name=body.name,
            category=body.category,
            default_unit=body.default_unit,
            food_state=body.food_state,
            emoji=body.emoji,
            is_staple=body.is_staple,
            cuisines=list(body.cuisines),
            diet_tags=list(body.diet_tags),
            use_soon_days=body.use_soon_days,
            review_status=body.review_status,
        )
        ctx.session.add(row)
        await ctx.session.flush()
        for alias in body.aliases:
            await _add_alias(ctx, row.id, s.AliasIn(alias=alias))
        for code, status in body.allergens.items():
            ctx.session.add(
                IngredientAllergen(
                    ingredient_id=row.id,
                    allergen_code=code,
                    status=status,
                    source="editor",
                    reviewed_at=utcnow(),
                )
            )
        await ctx.session.flush()
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="ingredient.create",
            resource_type="ingredient",
            resource_id=str(row.id),
            delta={"slug": body.slug, "review_status": body.review_status},
        )
        return await service.ingredient_detail(ctx.session, row.id)

    return await _idempotent(ctx, "admin.ingredient.create", idempotency_key, _body(body), 201, run)


@router.patch("/ingredients/{ingredient_id}", operation_id="adminUpdateIngredient")
async def update_ingredient(
    ingredient_id: uuid.UUID, body: s.IngredientPatch, ctx: Editor
) -> s.IngredientDetail:
    row = await _ingredient(ctx, ingredient_id)
    changes = body.model_dump(exclude_unset=True)
    field_map = {"name": "canonical_name"}
    for key, value in changes.items():
        setattr(row, field_map.get(key, key), list(value) if isinstance(value, list) else value)
    row.version += 1
    await ctx.session.flush()
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="editor",
        action="ingredient.update",
        resource_type="ingredient",
        resource_id=str(row.id),
        delta={"fields": sorted(changes)},
    )
    return await service.ingredient_detail(ctx.session, row.id)


async def _add_alias(ctx: Ctx, ingredient_id: uuid.UUID, body: s.AliasIn) -> IngredientAlias:
    normalized = normalize_alias(body.alias)
    taken = (
        await ctx.session.execute(
            select(IngredientAlias).where(
                IngredientAlias.normalized_alias == normalized, IngredientAlias.locale == body.locale
            )
        )
    ).scalar_one_or_none()
    if taken is not None:
        raise conflict(
            "alias_taken",
            "This alias already points at an ingredient",
            ingredient_id=str(taken.ingredient_id),
        )
    alias = IngredientAlias(
        ingredient_id=ingredient_id, locale=body.locale, alias=body.alias.strip(), normalized_alias=normalized
    )
    ctx.session.add(alias)
    await ctx.session.flush()
    return alias


@router.post(
    "/ingredients/{ingredient_id}/aliases",
    operation_id="adminAddAlias",
    status_code=201,
    response_model=s.AliasOut,
)
async def add_alias(
    ingredient_id: uuid.UUID, body: s.AliasIn, ctx: Editor, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.AliasOut:
        await _ingredient(ctx, ingredient_id)
        alias = await _add_alias(ctx, ingredient_id, body)
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="ingredient.alias.add",
            resource_type="ingredient",
            resource_id=str(ingredient_id),
            delta={"alias": alias.alias, "locale": alias.locale},
        )
        return s.AliasOut(id=alias.id, alias=alias.alias, locale=alias.locale)

    return await _idempotent(
        ctx, "admin.alias.add", idempotency_key, _body(body, ingredient=ingredient_id), 201, run
    )


@router.delete(
    "/ingredients/{ingredient_id}/aliases/{alias_id}", operation_id="adminDeleteAlias", status_code=204
)
async def delete_alias(ingredient_id: uuid.UUID, alias_id: uuid.UUID, ctx: Editor) -> Response:
    result = await ctx.session.execute(
        delete(IngredientAlias)
        .where(IngredientAlias.id == alias_id, IngredientAlias.ingredient_id == ingredient_id)
        .returning(IngredientAlias.alias)
    )
    removed = result.scalar_one_or_none()
    if removed is None:
        raise not_found("Alias")
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="editor",
        action="ingredient.alias.delete",
        resource_type="ingredient",
        resource_id=str(ingredient_id),
        delta={"alias": removed},
    )
    return Response(status_code=204)


@router.put("/ingredients/{ingredient_id}/allergens/{code}", operation_id="adminSetAllergen")
async def set_allergen(
    ingredient_id: uuid.UUID, code: s.AllergenCode, body: s.AllergenIn, ctx: Editor
) -> s.IngredientDetail:
    await _ingredient(ctx, ingredient_id)
    link = await ctx.session.get(IngredientAllergen, (ingredient_id, code))
    before = link.status if link else None
    if link is None:
        ctx.session.add(
            IngredientAllergen(
                ingredient_id=ingredient_id,
                allergen_code=code,
                status=body.status,
                source="editor",
                reviewed_at=utcnow(),
            )
        )
    else:
        link.status, link.source, link.reviewed_at = body.status, "editor", utcnow()
    await ctx.session.flush()
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="editor",
        action="ingredient.allergen.set",
        resource_type="ingredient",
        resource_id=str(ingredient_id),
        delta={"allergen": code, "from": before, "to": body.status},
    )
    return await service.ingredient_detail(ctx.session, ingredient_id)


@router.delete(
    "/ingredients/{ingredient_id}/allergens/{code}", operation_id="adminDeleteAllergen", status_code=204
)
async def delete_allergen(ingredient_id: uuid.UUID, code: s.AllergenCode, ctx: Editor) -> Response:
    link = await ctx.session.get(IngredientAllergen, (ingredient_id, code))
    if link is None:
        raise not_found("Allergen link")
    await ctx.session.delete(link)
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="editor",
        action="ingredient.allergen.delete",
        resource_type="ingredient",
        resource_id=str(ingredient_id),
        delta={"allergen": code},
    )
    return Response(status_code=204)


@router.put("/ingredients/{ingredient_id}/conversions/{unit}", operation_id="adminSetConversion")
async def set_conversion(
    ingredient_id: uuid.UUID, unit: s.Unit, body: s.ConversionIn, ctx: Reviewer
) -> s.IngredientDetail:
    await _ingredient(ctx, ingredient_id)
    row = (
        await ctx.session.execute(
            select(UnitConversion).where(
                UnitConversion.ingredient_id == ingredient_id,
                UnitConversion.from_unit == unit,
                UnitConversion.food_state == body.food_state,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = UnitConversion(ingredient_id=ingredient_id, from_unit=unit, food_state=body.food_state)
        ctx.session.add(row)
    else:
        row.version += 1
    row.grams, row.edible_fraction, row.source = body.grams, body.edible_fraction, body.source
    await ctx.session.flush()
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="nutrition_reviewer",
        action="ingredient.conversion.set",
        resource_type="ingredient",
        resource_id=str(ingredient_id),
        delta={"unit": unit, "grams": str(body.grams), "edible_fraction": str(body.edible_fraction)},
    )
    return await service.ingredient_detail(ctx.session, ingredient_id)


# ---------------------------------------------------------------- recipes


async def _recipe(ctx: Ctx, recipe_id: uuid.UUID, *, lock: bool = False) -> Recipe:
    stmt = select(Recipe).where(Recipe.id == recipe_id)
    if lock:
        stmt = stmt.with_for_update()
    recipe = (await ctx.session.execute(stmt)).scalar_one_or_none()
    if recipe is None or recipe.owner_type != "catalog":
        raise not_found("Recipe")
    return recipe


async def _admin_recipe(ctx: Ctx, recipe: Recipe) -> s.AdminRecipeOut:
    versions = (
        await ctx.session.execute(
            select(RecipeVersion)
            .where(RecipeVersion.recipe_id == recipe.id)
            .order_by(RecipeVersion.version_number)
        )
    ).scalars()
    return s.AdminRecipeOut(
        id=recipe.id,
        slug=recipe.slug,
        status=recipe.status,
        trust_tier=recipe.trust_tier,
        current_version_id=recipe.current_version_id,
        published_at=recipe.published_at,
        withdrawn_at=recipe.withdrawn_at,
        versions=[
            s.VersionOut(
                id=v.id,
                version_number=v.version_number,
                title=v.title,
                review_state=v.review_state,
                published_at=v.published_at,
                nutrition=service.nutrition_model(v.nutrition_snapshot),
            )
            for v in versions
        ],
    )


async def _add_version(ctx: Ctx, recipe: Recipe, body: s.VersionIn) -> RecipeVersion:
    if body.rights_id is not None and await ctx.session.get(ContentRights, body.rights_id) is None:
        raise ApiError(422, "rights_not_found", "Content rights record not found")
    ingredient_ids = {line.ingredient_id for line in body.ingredients}
    found = set(
        (await ctx.session.execute(select(Ingredient.id).where(Ingredient.id.in_(ingredient_ids)))).scalars()
    )
    if found != ingredient_ids:
        raise ApiError(422, "unknown_ingredient", "Some ingredients don't exist")
    number = (
        await ctx.session.execute(
            select(func.coalesce(func.max(RecipeVersion.version_number), 0)).where(
                RecipeVersion.recipe_id == recipe.id
            )
        )
    ).scalar_one()
    version = RecipeVersion(
        recipe_id=recipe.id,
        version_number=number + 1,
        title=body.title,
        summary=body.summary,
        emoji=body.emoji,
        cuisine=body.cuisine,
        meal_types=list(body.meal_types),
        categories=list(body.categories),
        equipment=list(body.equipment),
        steps=list(body.steps),
        yield_servings=body.yield_servings,
        time_minutes=body.time_minutes,
        spice=body.spice,
        rights_id=body.rights_id,
        nutrition_assumptions=list(body.nutrition_assumptions),
        review_state="draft",
    )
    ctx.session.add(version)
    await ctx.session.flush()
    for position, line in enumerate(body.ingredients):
        ctx.session.add(
            RecipeIngredient(
                recipe_version_id=version.id,
                position=position,
                ingredient_id=line.ingredient_id,
                amount=line.amount,
                unit=line.unit,
                food_state=line.food_state,
                optional=line.optional,
                preparation_note=line.preparation_note,
            )
        )
    await ctx.session.flush()
    return version


@router.post("/recipes", operation_id="adminCreateRecipe", status_code=201, response_model=s.AdminRecipeOut)
async def create_recipe(body: s.RecipeCreate, ctx: Editor, idempotency_key: IdemKey = None) -> JSONResponse:
    async def run() -> s.AdminRecipeOut:
        if (await ctx.session.execute(select(Recipe.id).where(Recipe.slug == body.slug))).first():
            raise conflict("slug_taken", "A recipe with this slug exists")
        recipe = Recipe(slug=body.slug, owner_type="catalog", trust_tier=3, status="draft")
        ctx.session.add(recipe)
        await ctx.session.flush()
        version = await _add_version(ctx, recipe, body.version)
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="recipe.create",
            resource_type="recipe",
            resource_id=str(recipe.id),
            delta={"slug": body.slug, "version_id": str(version.id)},
        )
        return await _admin_recipe(ctx, recipe)

    return await _idempotent(ctx, "admin.recipe.create", idempotency_key, _body(body), 201, run)


@router.get("/recipes/{recipe_id}", operation_id="adminGetRecipe")
async def get_recipe(recipe_id: uuid.UUID, ctx: Editor) -> s.AdminRecipeOut:
    return await _admin_recipe(ctx, await _recipe(ctx, recipe_id))


@router.post(
    "/recipes/{recipe_id}/versions",
    operation_id="adminCreateRecipeVersion",
    status_code=201,
    response_model=s.AdminRecipeOut,
)
async def create_version(
    recipe_id: uuid.UUID, body: s.VersionIn, ctx: Editor, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.AdminRecipeOut:
        recipe = await _recipe(ctx, recipe_id, lock=True)
        version = await _add_version(ctx, recipe, body)
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="recipe.version.create",
            resource_type="recipe",
            resource_id=str(recipe.id),
            delta={"version_id": str(version.id), "version_number": version.version_number},
        )
        return await _admin_recipe(ctx, recipe)

    return await _idempotent(
        ctx, "admin.recipe.version", idempotency_key, _body(body, recipe=recipe_id), 201, run
    )


async def _version(ctx: Ctx, version_id: uuid.UUID) -> RecipeVersion:
    version = await ctx.session.get(RecipeVersion, version_id)
    if version is None:
        raise not_found("Recipe version")
    owner_type = (
        await ctx.session.execute(select(Recipe.owner_type).where(Recipe.id == version.recipe_id))
    ).scalar_one_or_none()
    if owner_type != "catalog":
        # Catalog editors act on catalog content only; user recipes belong to trust & safety (D-023).
        raise not_found("Recipe version")
    return version


@router.get("/recipe-versions/{version_id}/publish-check", operation_id="adminPublishCheck")
async def publish_check(
    version_id: uuid.UUID, ctx: Editor, allow_partial_nutrition: bool = False
) -> s.PublishCheck:
    version = await _version(ctx, version_id)
    blockers, unmapped, snapshot = await service.publish_check(
        ctx.session, version, allow_partial=allow_partial_nutrition
    )
    return s.PublishCheck(
        version_id=version.id,
        ready=not blockers,
        blockers=blockers,
        unmapped_ingredients=unmapped,
        nutrition=s.Nutrition.model_validate(snapshot),
    )


@router.post(
    "/recipe-versions/{version_id}/review", operation_id="adminReviewVersion", response_model=s.VersionOut
)
async def review_version(
    version_id: uuid.UUID, body: s.VersionReview, ctx: Editor, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.VersionOut:
        version = await _version(ctx, version_id)
        if version.published_at is not None:
            raise conflict("version_published", "A published version is immutable; create a new version")
        before = version.review_state
        version.review_state = body.decision
        version.reviewed_by = ctx.user_id
        await ctx.session.flush()
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="recipe.version.review",
            resource_type="recipe_version",
            resource_id=str(version.id),
            delta={"from": before, "to": body.decision, "note": body.note},
        )
        return s.VersionOut(
            id=version.id,
            version_number=version.version_number,
            title=version.title,
            review_state=version.review_state,
            published_at=version.published_at,
            nutrition=service.nutrition_model(version.nutrition_snapshot),
        )

    return await _idempotent(
        ctx, "admin.version.review", idempotency_key, _body(body, version=version_id), 200, run
    )


@router.post(
    "/recipes/{recipe_id}/publish", operation_id="adminPublishRecipe", response_model=s.AdminRecipeOut
)
async def publish_recipe(
    recipe_id: uuid.UUID, body: s.PublishIn, ctx: Editor, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.AdminRecipeOut:
        recipe = await _recipe(ctx, recipe_id, lock=True)
        version = await _version(ctx, body.version_id)
        snapshot = await service.publish_version(
            ctx.session, recipe, version, allow_partial=body.allow_partial_nutrition
        )
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="recipe.publish",
            resource_type="recipe",
            resource_id=str(recipe.id),
            delta={
                "version_id": str(version.id),
                "nutrition_status": snapshot["status"],
                "missing": snapshot["missing"],
                "allow_partial_nutrition": body.allow_partial_nutrition,
            },
        )
        await emit(
            ctx.session, "recipe.published", {"recipe_id": str(recipe.id), "version_id": str(version.id)}
        )
        return await _admin_recipe(ctx, recipe)

    return await _idempotent(
        ctx, "admin.recipe.publish", idempotency_key, _body(body, recipe=recipe_id), 200, run
    )


@router.post(
    "/recipes/{recipe_id}/withdraw", operation_id="adminWithdrawRecipe", response_model=s.AdminRecipeOut
)
async def withdraw_recipe(
    recipe_id: uuid.UUID, body: s.WithdrawIn, ctx: Editor, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.AdminRecipeOut:
        recipe = await _recipe(ctx, recipe_id, lock=True)
        if recipe.status == "withdrawn":
            raise conflict("already_withdrawn", "This recipe is already withdrawn")
        before = recipe.status
        recipe.status = "withdrawn"
        recipe.withdrawn_at = utcnow()
        await ctx.session.flush()
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="recipe.withdraw",
            resource_type="recipe",
            resource_id=str(recipe.id),
            delta={"from": before, "reason": body.reason},
        )
        # Recommendations and share links react to this event (FR-12: no new recommendations).
        await emit(ctx.session, "recipe.withdrawn", {"recipe_id": str(recipe.id), "reason": body.reason})
        return await _admin_recipe(ctx, recipe)

    return await _idempotent(
        ctx, "admin.recipe.withdraw", idempotency_key, _body(body, recipe=recipe_id), 200, run
    )


# ---------------------------------------------------------------- mappings


async def _mapping(ctx: Ctx, mapping_id: uuid.UUID) -> IngredientFoodMapping:
    mapping = (
        await ctx.session.execute(
            select(IngredientFoodMapping).where(IngredientFoodMapping.id == mapping_id).with_for_update()
        )
    ).scalar_one_or_none()
    if mapping is None:
        raise not_found("Mapping")
    return mapping


@router.get("/mappings", operation_id="adminListMappings")
async def list_mappings(
    ctx: Reviewer,
    status: s.MappingStatus = "proposed",
    ingredient_id: uuid.UUID | None = None,
) -> list[s.MappingOut]:
    stmt = (
        select(IngredientFoodMapping)
        .join(Ingredient, Ingredient.id == IngredientFoodMapping.ingredient_id)
        .where(IngredientFoodMapping.review_status == status)
        .order_by(Ingredient.canonical_name, IngredientFoodMapping.valid_from)
        .limit(500)
    )
    if ingredient_id:
        stmt = stmt.where(IngredientFoodMapping.ingredient_id == ingredient_id)
    return [await service.mapping_out(ctx.session, m) for m in (await ctx.session.execute(stmt)).scalars()]


@router.post("/mappings", operation_id="adminProposeMapping", status_code=201, response_model=s.MappingOut)
async def propose_mapping(body: s.MappingIn, ctx: Reviewer, idempotency_key: IdemKey = None) -> JSONResponse:
    async def run() -> s.MappingOut:
        await _ingredient(ctx, body.ingredient_id)
        if await ctx.session.get(FoodSource, body.food_source_id) is None:
            raise not_found("Food")
        mapping = IngredientFoodMapping(
            ingredient_id=body.ingredient_id,
            food_source_id=body.food_source_id,
            food_state=body.food_state,
            confidence=body.confidence,
            method="manual",
            review_status="proposed",
        )
        ctx.session.add(mapping)
        await ctx.session.flush()
        await _audit_mapping(ctx, "mapping.propose", mapping, {})
        return await service.mapping_out(ctx.session, mapping)

    return await _idempotent(ctx, "admin.mapping.propose", idempotency_key, _body(body), 201, run)


async def _audit_mapping(ctx: Ctx, action: str, m: IngredientFoodMapping, extra: dict[str, Any]) -> None:
    await audit(
        ctx.session,
        actor_id=ctx.user_id,
        role="nutrition_reviewer",
        action=action,
        resource_type="ingredient_food_mapping",
        resource_id=str(m.id),
        delta={
            "ingredient_id": str(m.ingredient_id),
            "food_source_id": str(m.food_source_id),
            "status": m.review_status,
            **extra,
        },
    )


@router.post(
    "/mappings/{mapping_id}/approve", operation_id="adminApproveMapping", response_model=s.MappingOut
)
async def approve_mapping(
    mapping_id: uuid.UUID, body: s.MappingDecision, ctx: Reviewer, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.MappingOut:
        mapping = await service.approve_mapping(
            ctx.session, await _mapping(ctx, mapping_id), ctx.user_id, body.note
        )
        await _audit_mapping(
            ctx,
            "mapping.approve",
            mapping,
            {"supersedes_id": str(mapping.supersedes_id) if mapping.supersedes_id else None},
        )
        return await service.mapping_out(ctx.session, mapping)

    return await _idempotent(
        ctx, "admin.mapping.approve", idempotency_key, _body(body, mapping=mapping_id), 200, run
    )


@router.post("/mappings/{mapping_id}/reject", operation_id="adminRejectMapping", response_model=s.MappingOut)
async def reject_mapping(
    mapping_id: uuid.UUID, body: s.MappingDecision, ctx: Reviewer, idempotency_key: IdemKey = None
) -> JSONResponse:
    async def run() -> s.MappingOut:
        mapping = await _mapping(ctx, mapping_id)
        if mapping.review_status != "proposed":
            raise conflict("mapping_not_proposed", "Only proposed mappings can be rejected")
        mapping.review_status = "rejected"
        mapping.reviewed_by, mapping.reviewed_at, mapping.review_note = ctx.user_id, utcnow(), body.note
        await ctx.session.flush()
        await _audit_mapping(ctx, "mapping.reject", mapping, {"note": body.note})
        return await service.mapping_out(ctx.session, mapping)

    return await _idempotent(
        ctx, "admin.mapping.reject", idempotency_key, _body(body, mapping=mapping_id), 200, run
    )


@router.post(
    "/mappings/{mapping_id}/repoint", operation_id="adminRepointMapping", response_model=s.MappingOut
)
async def repoint_mapping(
    mapping_id: uuid.UUID, body: s.RepointIn, ctx: Reviewer, idempotency_key: IdemKey = None
) -> JSONResponse:
    """Supersede the reviewed mapping with a new one. Existing snapshots never change (T52)."""

    async def run() -> s.MappingOut:
        old = await _mapping(ctx, mapping_id)
        new = await service.repoint_mapping(ctx.session, old, body.food_source_id, ctx.user_id, body.note)
        await _audit_mapping(ctx, "mapping.repoint", new, {"supersedes_id": str(old.id), "note": body.note})
        return await service.mapping_out(ctx.session, new)

    try:
        return await _idempotent(
            ctx, "admin.mapping.repoint", idempotency_key, _body(body, mapping=mapping_id), 200, run
        )
    except IntegrityError as exc:  # a concurrent re-point won the unique reviewed slot
        raise conflict("mapping_conflict", "Another reviewer changed this mapping; reload") from exc
