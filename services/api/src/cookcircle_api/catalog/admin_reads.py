"""Staff read/listing endpoints the admin console needs (drafts, version content, rights, foods).

Catalog content only; same MFA + role rules as `admin_routes` (D-023, D-140).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from cookcircle_api.auth.deps import Ctx, require_staff
from cookcircle_api.catalog import schemas as s
from cookcircle_api.catalog.admin_routes import IdemKey, _body, _idempotent
from cookcircle_api.common.errors import not_found
from cookcircle_api.common.ops import audit

router = APIRouter(prefix="/v1/admin", tags=["catalog-admin"])
Editor = Annotated[Ctx, Depends(require_staff("editor"))]
Reviewer = Annotated[Ctx, Depends(require_staff("nutrition_reviewer"))]


class AdminRecipeSummary(BaseModel):
    id: uuid.UUID
    slug: str
    status: str
    title: str | None
    cuisine: str | None
    latest_version_id: uuid.UUID | None
    latest_review_state: str | None
    current_version_id: uuid.UUID | None
    nutrition_status: str | None
    updated_at: datetime


@router.get("/recipes", operation_id="adminListRecipes")
async def list_recipes(
    ctx: Editor,
    status: Literal["draft", "in_review", "published", "withdrawn"] | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AdminRecipeSummary]:
    rows = (
        await ctx.session.execute(
            text(
                "select r.id, r.slug, r.status, r.current_version_id, v.id as latest_version_id, v.title, v.cuisine,"
                " v.review_state, v.nutrition_snapshot->>'status' as nutrition_status,"
                " greatest(r.created_at, v.created_at) as updated_at"
                " from app.recipes r"
                " left join lateral (select * from app.recipe_versions x where x.recipe_id = r.id"
                "   order by x.version_number desc limit 1) v on true"
                " where r.owner_type = 'catalog'"
                " and (cast(:status as text) is null or r.status = :status)"
                " and (cast(:q as text) is null or v.title ilike '%' || :q || '%' or r.slug ilike '%' || :q || '%')"
                " order by updated_at desc limit :limit"
            ),
            {"status": status, "q": q, "limit": limit},
        )
    ).all()
    return [
        AdminRecipeSummary(
            id=r.id,
            slug=r.slug,
            status=r.status,
            title=r.title,
            cuisine=r.cuisine,
            latest_version_id=r.latest_version_id,
            latest_review_state=r.review_state,
            current_version_id=r.current_version_id,
            nutrition_status=r.nutrition_status,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


class VersionDetail(s.VersionIn):
    model_config = ConfigDict(extra="ignore")
    id: uuid.UUID
    recipe_id: uuid.UUID
    version_number: int
    review_state: str
    published_at: datetime | None


@router.get("/recipe-versions/{version_id}", operation_id="adminGetRecipeVersion")
async def get_version(ctx: Editor, version_id: uuid.UUID) -> VersionDetail:
    """Full content of a version (incl. drafts and each line's food state) for the editor."""
    v = (
        await ctx.session.execute(
            text(
                "select v.* from app.recipe_versions v join app.recipes r on r.id = v.recipe_id"
                " where v.id = :v and r.owner_type = 'catalog'"
            ),
            {"v": version_id},
        )
    ).first()
    if v is None:
        raise not_found("Recipe version")
    lines = (
        await ctx.session.execute(
            text(
                "select ingredient_id, amount, unit, food_state, optional, preparation_note"
                " from app.recipe_ingredients where recipe_version_id = :v order by position"
            ),
            {"v": version_id},
        )
    ).all()
    return VersionDetail.model_validate(
        {
            **dict(v._mapping),
            "nutrition_assumptions": v.nutrition_assumptions or [],
            "ingredients": [dict(line._mapping) for line in lines],
        }
    )


class RightsOut(BaseModel):
    id: uuid.UUID
    owner: str
    license_type: str
    source_url: str | None
    attribution: str | None
    display_allowed: bool
    store_allowed: bool
    offline_allowed: bool
    training_allowed: bool
    expires_at: datetime | None


class RightsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: str = Field(min_length=1, max_length=200)
    license_type: str = Field(min_length=1, max_length=80)
    source_url: str | None = Field(default=None, max_length=500, pattern=r"^https://")
    attribution: str | None = Field(default=None, max_length=300)
    display_allowed: bool = False
    store_allowed: bool = False
    offline_allowed: bool = False
    training_allowed: bool = False
    expires_at: datetime | None = None


@router.get("/content-rights", operation_id="adminListContentRights")
async def list_rights(ctx: Editor) -> list[RightsOut]:
    rows = (
        await ctx.session.execute(text("select * from app.content_rights order by created_at desc"))
    ).all()
    return [RightsOut.model_validate(dict(r._mapping)) for r in rows]


@router.post(
    "/content-rights", operation_id="adminCreateContentRights", status_code=201, response_model=RightsOut
)
async def create_rights(ctx: Editor, body: RightsIn, idempotency_key: IdemKey = None) -> JSONResponse:
    """Each permission flag is independent; a source URL alone grants nothing (§11).

    Idempotent: a double submit with the same key returns the first record instead of a duplicate.
    """

    async def run() -> RightsOut:
        row = (
            await ctx.session.execute(
                text(
                    "insert into app.content_rights (owner, license_type, source_url, attribution, display_allowed,"
                    " store_allowed, offline_allowed, training_allowed, expires_at) values (:owner, :license_type,"
                    " :source_url, :attribution, :display_allowed, :store_allowed, :offline_allowed,"
                    " :training_allowed, :expires_at) returning *"
                ),
                body.model_dump(),
            )
        ).one()
        await audit(
            ctx.session,
            actor_id=ctx.user_id,
            role="editor",
            action="rights.create",
            resource_type="content_rights",
            resource_id=str(row.id),
            delta={"license_type": body.license_type, "training_allowed": body.training_allowed},
        )
        return RightsOut.model_validate(dict(row._mapping))

    return await _idempotent(ctx, "admin.rights.create", idempotency_key, _body(body), 201, run)


class FoodHit(BaseModel):
    id: uuid.UUID
    provider: str
    data_version: str
    description: str
    description_fr: str | None
    food_state: str
    kcal_per_100g: Decimal | None
    reviewed_mappings: int


@router.get("/foods", operation_id="adminSearchFoods")
async def search_foods(
    ctx: Reviewer,
    q: Annotated[str, Query(min_length=2, max_length=80)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[FoodHit]:
    """All imported foods (mapped or not), for proposing or re-pointing mappings."""
    rows = (
        await ctx.session.execute(
            text(
                "select f.id, f.provider, f.data_version, f.description, f.description_fr, f.food_state,"
                " (select value from app.food_nutrients n where n.food_source_id = f.id"
                "   and n.nutrient_code = 'energy_kcal') as kcal,"
                " (select count(*) from app.ingredient_food_mappings m where m.food_source_id = f.id"
                "   and m.review_status = 'reviewed') as mapped"
                " from app.food_sources f"
                " where f.description ilike '%' || :q || '%' or coalesce(f.description_fr, '') ilike '%' || :q || '%'"
                " order by (lower(f.description) like lower(:q) || '%') desc, length(f.description) limit :limit"
            ),
            {"q": q, "limit": limit},
        )
    ).all()
    return [
        FoodHit(
            id=r.id,
            provider=r.provider,
            data_version=r.data_version,
            description=r.description,
            description_fr=r.description_fr,
            food_state=r.food_state,
            kcal_per_100g=r.kcal,
            reviewed_mappings=r.mapped,
        )
        for r in rows
    ]
