"""Cooking: preview, confirm (one locked transaction), undo and household history (FR-08, E06)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query
from fastapi.responses import JSONResponse

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.cooking import schemas as s
from cookcircle_api.cooking import service
from cookcircle_api.pantry.service import require_active_membership

router = APIRouter(prefix="/v1", tags=["cooking"])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]

CONFLICTS: dict[int | str, dict[str, Any]] = {
    409: {"description": "insufficient_stock (with `plan`), already_undone or request_in_progress"},
}


@router.post("/cook-events/preview", operation_id="previewCook")
async def preview_cook(ctx: CtxDep, body: s.CookRequest) -> s.CookPlan:
    """What confirming would do to the pantry right now. Writes nothing."""
    return await service.preview(ctx.session, ctx.household_id, body)


@router.post(
    "/cook-events",
    operation_id="confirmCook",
    response_model=s.CookEventOut,
    status_code=201,
    responses=CONFLICTS,
)
async def confirm_cook(
    ctx: CtxDep, body: s.CookConfirm, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Record a household batch and deduct confirmed known stock. Never logs anyone's intake."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        out = await service.confirm(
            ctx.session,
            household_id=ctx.household_id,
            actor_id=ctx.user_id,
            operation_key=f"{ctx.user_id}:{idempotency_key}",
            body=body,
        )
        return 201, out

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"cook.confirm:{ctx.household_id}",
        idempotency_key,
        body.model_dump(mode="json"),
        handler,
    )


@router.post(
    "/cook-events/{cook_event_id}/undo",
    operation_id="undoCook",
    response_model=s.UndoOut,
    responses=CONFLICTS,
)
async def undo_cook(
    ctx: CtxDep, cook_event_id: uuid.UUID, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Compensating stock change. Diary entries are never touched; see `dependent_intake_entries`."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 200, await service.undo(
            ctx.session, household_id=ctx.household_id, actor_id=ctx.user_id, cook_event_id=cook_event_id
        )

    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"cook.undo:{ctx.household_id}",
        idempotency_key,
        {"cook_event_id": str(cook_event_id)},
        handler,
    )


@router.get("/cook-events", operation_id="listCookEvents")
async def list_cook_events(
    ctx: CtxDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[s.CookHistoryItem]:
    return await service.history(ctx.session, ctx.household_id, limit)
