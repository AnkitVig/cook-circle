"""Weekly plans, reservations, shopping lists and leftovers (C2-C, C2-D, D-081).

Everything here is household-shared and behind the `planning.enabled` kill switch (D-090).
Plans and reservations never change physical stock; the only stock write is the explicit
shopping-list "add to pantry" action, which goes through the pantry service.
"""

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Path, Query, Response
from fastapi.responses import JSONResponse

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.pantry.service import require_active_membership
from cookcircle_api.planning import leftovers, service, shopping
from cookcircle_api.planning import schemas as s


async def planning_enabled(ctx: CtxDep) -> None:
    if not await is_enabled(ctx.session, "planning.enabled"):
        raise ApiError(404, "planning_unavailable", "Meal planning is not available right now")


router = APIRouter(prefix="/v1", tags=["planning"], dependencies=[Depends(planning_enabled)])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]
WeekStart = Annotated[date, Path(description="First day of the plan week (any weekday; the week is 7 days)")]

CONFLICTS: dict[int | str, dict[str, Any]] = {
    409: {"description": "over_reservation (with `lines`), stale_version or request_in_progress"},
}


# ---------------------------------------------------------------- meal plans


@router.get("/meal-plans/{week_start}", operation_id="getMealPlan")
async def get_meal_plan(ctx: CtxDep, week_start: WeekStart) -> s.MealPlanOut:
    plan = await service.get_plan(ctx.session, ctx.household_id, week_start)
    if plan is None:
        raise not_found("Meal plan")
    return await service.plan_out(ctx.session, plan)


@router.put(
    "/meal-plans/{week_start}",
    operation_id="createMealPlan",
    response_model=s.MealPlanOut,
    responses={201: {"model": s.MealPlanOut, "description": "Created"}},
)
async def create_meal_plan(ctx: CtxDep, week_start: WeekStart) -> JSONResponse:
    """Create the week's plan, or return it if it exists (safe to retry)."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    plan, created = await service.ensure_plan(ctx.session, ctx.household_id, week_start, ctx.user_id)
    out = await service.plan_out(ctx.session, plan)
    return JSONResponse(out.model_dump(mode="json"), status_code=201 if created else 200)


@router.post(
    "/meal-plans/{week_start}/items",
    operation_id="addMealPlanItem",
    response_model=s.PlanItemOut,
    status_code=201,
    responses=CONFLICTS,
)
async def add_meal_plan_item(
    ctx: CtxDep, week_start: WeekStart, body: s.PlanItemCreate, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Plan a meal and softly reserve the known stock it needs. Physical stock is unchanged."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 201, await service.add_item(
            ctx.session,
            household_id=ctx.household_id,
            actor_id=ctx.user_id,
            week_start=week_start,
            body=body,
        )

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"plan.add:{ctx.household_id}",
        idempotency_key,
        {"week_start": week_start.isoformat(), **body.model_dump(mode="json")},
        handler,
    )


@router.patch("/meal-plan-items/{item_id}", operation_id="updateMealPlanItem", responses=CONFLICTS)
async def update_meal_plan_item(ctx: CtxDep, item_id: uuid.UUID, body: s.PlanItemPatch) -> s.PlanItemOut:
    """Move, resize or skip a planned meal. Skipping releases its reservations."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    return await service.update_item(ctx.session, household_id=ctx.household_id, item_id=item_id, body=body)


@router.delete("/meal-plan-items/{item_id}", operation_id="deleteMealPlanItem", status_code=204)
async def delete_meal_plan_item(ctx: CtxDep, item_id: uuid.UUID) -> Response:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    await service.delete_item(ctx.session, household_id=ctx.household_id, item_id=item_id)
    return Response(status_code=204)


@router.get("/pantry/availability", operation_id="getPantryAvailability")
async def get_pantry_availability(ctx: CtxDep) -> s.AvailabilityOut:
    """Per lot: physical quantity, what planned meals hold, and what is still free."""
    return await service.availability(ctx.session, ctx.household_id)


# ---------------------------------------------------------------- shopping lists


@router.post(
    "/meal-plans/{week_start}/shopping-list",
    operation_id="generateShoppingList",
    response_model=s.ShoppingListOut,
    status_code=201,
)
async def generate_shopping_list(
    ctx: CtxDep, week_start: WeekStart, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Create or refresh the week's list: needs - held stock - free known stock."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        plan = await service.get_plan(ctx.session, ctx.household_id, week_start)
        if plan is None:
            raise not_found("Meal plan")
        return 201, await shopping.generate(
            ctx.session, household_id=ctx.household_id, actor_id=ctx.user_id, plan=plan
        )

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"shopping.generate:{ctx.household_id}",
        idempotency_key,
        {"week_start": week_start.isoformat()},
        handler,
    )


@router.get("/shopping-lists", operation_id="listShoppingLists")
async def list_shopping_lists(ctx: CtxDep) -> list[s.ShoppingListSummary]:
    return await shopping.summaries(ctx.session, ctx.household_id)


@router.post(
    "/shopping-lists", operation_id="createShoppingList", response_model=s.ShoppingListOut, status_code=201
)
async def create_shopping_list(
    ctx: CtxDep, body: s.ShoppingListCreate, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 201, await shopping.create_list(
            ctx.session, household_id=ctx.household_id, actor_id=ctx.user_id, title=body.title
        )

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"shopping.create:{ctx.household_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


@router.get("/shopping-lists/{list_id}", operation_id="getShoppingList")
async def get_shopping_list(ctx: CtxDep, list_id: uuid.UUID) -> s.ShoppingListOut:
    return await shopping.get_list(ctx.session, ctx.household_id, list_id)


@router.post(
    "/shopping-lists/{list_id}/items",
    operation_id="addShoppingItem",
    response_model=s.ShoppingItemOut,
    status_code=201,
)
async def add_shopping_item(
    ctx: CtxDep, list_id: uuid.UUID, body: s.ShoppingItemCreate, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 201, await shopping.add_manual_item(
            ctx.session, household_id=ctx.household_id, list_id=list_id, body=body
        )

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"shopping.item:{ctx.household_id}",
        idempotency_key,
        {"list_id": str(list_id), **body.model_dump(mode="json")},
        handler,
    )


@router.patch("/shopping-lists/{list_id}/items/{item_id}", operation_id="updateShoppingItem")
async def update_shopping_item(
    ctx: CtxDep, list_id: uuid.UUID, item_id: uuid.UUID, body: s.ShoppingItemPatch
) -> s.ShoppingItemOut:
    """Tick off or edit. Ticking is a note only: it never adds pantry stock."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    return await shopping.update_item(
        ctx.session,
        household_id=ctx.household_id,
        actor_id=ctx.user_id,
        list_id=list_id,
        item_id=item_id,
        body=body,
    )


@router.delete(
    "/shopping-lists/{list_id}/items/{item_id}", operation_id="deleteShoppingItem", status_code=204
)
async def delete_shopping_item(ctx: CtxDep, list_id: uuid.UUID, item_id: uuid.UUID) -> Response:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    await shopping.delete_item(ctx.session, household_id=ctx.household_id, list_id=list_id, item_id=item_id)
    return Response(status_code=204)


@router.post(
    "/shopping-lists/{list_id}/add-to-pantry",
    operation_id="addShoppingItemsToPantry",
    response_model=s.AddToPantryOut,
    responses={409: {"description": "already_added or request_in_progress"}},
)
async def add_shopping_items_to_pantry(
    ctx: CtxDep, list_id: uuid.UUID, body: s.AddToPantry, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Explicitly put bought items in the pantry as new lots (a purchase is not stock until now)."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 200, await shopping.add_to_pantry(
            ctx.session,
            household_id=ctx.household_id,
            actor_id=ctx.user_id,
            list_id=list_id,
            body=body,
            operation_key=f"shopping:{ctx.user_id}:{idempotency_key}",
        )

    # Same household-scoped pantry scope as a direct add (D-119).
    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"pantry.add:{ctx.household_id}",
        idempotency_key,
        {"list_id": str(list_id), **body.model_dump(mode="json")},
        handler,
    )


@router.get(
    "/shopping-lists/{list_id}/export.txt",
    operation_id="exportShoppingListText",
    response_class=Response,
    responses={200: {"content": {"text/plain": {}}, "description": "Plain text for share sheet and copy"}},
)
async def export_shopping_list_text(ctx: CtxDep, list_id: uuid.UUID) -> Response:
    lst = await shopping.get_list(ctx.session, ctx.household_id, list_id)
    return Response(shopping.export_text(lst), media_type="text/plain; charset=utf-8")


@router.get(
    "/shopping-lists/{list_id}/export.pdf",
    operation_id="exportShoppingListPdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "Printable list"}},
)
async def export_shopping_list_pdf(ctx: CtxDep, list_id: uuid.UUID) -> Response:
    lst = await shopping.get_list(ctx.session, ctx.household_id, list_id)
    return Response(
        shopping.export_pdf(lst),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="shopping-list.pdf"'},
    )


# ---------------------------------------------------------------- leftovers


@router.get("/leftovers", operation_id="listLeftovers")
async def list_leftovers(
    ctx: CtxDep, include_closed: Annotated[bool, Query()] = False
) -> list[s.LeftoverOut]:
    return await leftovers.views(ctx.session, ctx.household_id, include_closed=include_closed)


@router.post("/leftovers", operation_id="createLeftovers", response_model=s.LeftoverOut, status_code=201)
async def create_leftovers(
    ctx: CtxDep, body: s.LeftoverCreate, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Keep remaining portions of a cook as leftovers. Never touches the raw-ingredient pantry."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 201, await leftovers.create(
            ctx.session, household_id=ctx.household_id, actor_id=ctx.user_id, body=body
        )

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"leftovers.create:{ctx.household_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


@router.patch("/leftovers/{batch_id}", operation_id="updateLeftovers")
async def update_leftovers(ctx: CtxDep, batch_id: uuid.UUID, body: s.LeftoverPatch) -> s.LeftoverOut:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    return await leftovers.update(ctx.session, household_id=ctx.household_id, batch_id=batch_id, body=body)


@router.post("/leftovers/{batch_id}/discard", operation_id="discardLeftovers")
async def discard_leftovers(ctx: CtxDep, batch_id: uuid.UUID) -> s.LeftoverOut:
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)
    return await leftovers.discard(ctx.session, household_id=ctx.household_id, batch_id=batch_id)
