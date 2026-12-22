"""Public catalog API: ingredients, recipes and foods (FR-03, FR-07, FR-09, Part 1d).

Anonymous callers get an RLS context with no user, so only reviewed ingredients and published
recipes are visible. A bearer token is optional; when present it is fully verified and its
identity goes into the RLS context (so an MFA-verified editor can preview a draft).
"""

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.auth.jwt import verify_token
from cookcircle_api.catalog import schemas as s
from cookcircle_api.catalog import service
from cookcircle_api.catalog.models import FoodSource, Ingredient, IngredientFoodMapping
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.db import scoped_session
from cookcircle_api.nutrition.engine import food_amount_snapshot

router = APIRouter(prefix="/v1", tags=["catalog"])


async def catalog_session(
    authorization: Annotated[str | None, Header()] = None,
) -> AsyncIterator[AsyncSession]:
    if not authorization:
        async with scoped_session(None) as session:
            yield session
        return
    if not authorization.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "Sign in to continue", headers={"WWW-Authenticate": "Bearer"})
    claims = await verify_token(authorization.split(" ", 1)[1].strip())
    async with scoped_session(claims.user_id, None, claims.aal) as session:
        status = (
            await session.execute(text("select status from app.profiles where id = app.current_user_id()"))
        ).scalar_one_or_none()
        if status in ("suspended", "deleted"):
            # Same rule as get_ctx: an inactive account never acts under its identity (review item 2).
            raise ApiError(403, "account_inactive", "This account is not active")
        yield session


CatalogSession = Annotated[AsyncSession, Depends(catalog_session)]


@router.get("/ingredients", operation_id="searchIngredients")
async def search_ingredients(
    session: CatalogSession,
    q: Annotated[str | None, Query(max_length=60)] = None,
    cuisine: s.Cuisine | None = None,
    category: s.Category | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[s.IngredientOut]:
    """Typeahead over canonical names and aliases ("jeera" finds cumin); prefix matches first."""
    return await service.search_ingredients(session, q, cuisine, category, limit)


@router.get("/ingredients/{ingredient_id}", operation_id="getIngredient")
async def get_ingredient(ingredient_id: uuid.UUID, session: CatalogSession) -> s.IngredientDetail:
    return await service.ingredient_detail(session, ingredient_id)


@router.get("/recipes", operation_id="listRecipes")
async def list_recipes(
    session: CatalogSession, cuisine: s.Cuisine | None = None, meal_type: s.MealType | None = None
) -> list[s.RecipeSummary]:
    """Published recipes only. Drafts are never listed, even for staff."""
    return await service.list_recipes(session, cuisine, meal_type)


@router.get("/recipes/{id_or_slug}", operation_id="getRecipe")
async def get_recipe(
    id_or_slug: str,
    session: CatalogSession,
    servings: Annotated[Decimal | None, Query(gt=0, le=100, max_digits=6, decimal_places=2)] = None,
) -> s.RecipeDetail:
    """Recipe with ingredient amounts scaled to `servings` and nutrition for that many servings.

    `nutrition` stays per serving; `nutrition_for_servings` is the scaled figure (T48).
    """
    return await service.recipe_detail(session, id_or_slug, servings)


@router.get("/foods/search", operation_id="searchFoods")
async def search_foods(
    session: CatalogSession, q: Annotated[str, Query(min_length=2, max_length=60)]
) -> list[s.FoodOut]:
    """Reviewed catalog foods for quick intake logging (FR-09), with their source label."""
    return await service.search_foods(session, q)


@router.get("/foods/{food_id}", operation_id="getFood")
async def get_food(
    food_id: uuid.UUID,
    session: CatalogSession,
    amount: Annotated[Decimal, Query(gt=0, le=100000, max_digits=10, decimal_places=3)] = Decimal(100),
    unit: s.Unit = "g",
) -> s.FoodAmountOut:
    """Nutrients for an amount of a food; 422 `no_conversion` if the unit has no reviewed conversion."""
    food = await session.get(FoodSource, food_id)
    if food is None:
        raise not_found("Food")
    ingredient = (
        await session.execute(
            select(Ingredient)
            .join(IngredientFoodMapping, IngredientFoodMapping.ingredient_id == Ingredient.id)
            .where(
                IngredientFoodMapping.food_source_id == food_id,
                IngredientFoodMapping.review_status == "reviewed",
            )
            .order_by(Ingredient.slug)
            .limit(1)
        )
    ).scalar_one_or_none()
    snapshot = await food_amount_snapshot(session, food_id, amount, unit)
    return s.FoodAmountOut(
        food=service.food_out(food, ingredient), nutrition=s.Nutrition.model_validate(snapshot)
    )
