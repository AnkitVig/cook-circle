"""Receipt import (C2-B): upload → proposed lines → review every line → accept into the pantry.

Behind the `receipts.import.enabled` kill switch (default off, D-090); disabled ⇒ 404
`receipts_unavailable`. Everything here is private to the uploader (RLS own-only); other
household members only ever see the accepted pantry lots.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import JSONResponse

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.idempotent import run_idempotent
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.pantry.service import require_active_membership
from cookcircle_api.receipts import schemas as s
from cookcircle_api.receipts import service
from cookcircle_api.settings import get_settings


async def receipts_enabled(ctx: CtxDep) -> None:
    if not await is_enabled(ctx.session, "receipts.import.enabled"):
        raise ApiError(404, "receipts_unavailable", "Receipt import isn't available", "Add items manually.")


router = APIRouter(prefix="/v1", tags=["receipts"], dependencies=[Depends(receipts_enabled)])

IdempotencyKey = Annotated[str | None, Header(description="Required; retries with the same key replay")]

IMAGE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "description": "The receipt photo as raw bytes (≤ 10 MB). Content-Type must match the image.",
        "content": {
            mime: {"schema": {"type": "string", "format": "binary"}}
            for mime in ("image/jpeg", "image/png", "image/heic", "image/webp")
        },
    }
}


@router.post(
    "/receipts",
    operation_id="uploadReceipt",
    response_model=s.ReceiptOut,
    status_code=202,
    openapi_extra=IMAGE_BODY,
    responses={
        409: {"description": "duplicate_receipt"},
        413: {"description": "too_large"},
        415: {"description": "unsupported_image"},
    },
)
async def upload_receipt(
    ctx: CtxDep, request: Request, content_type: Annotated[str, Header()] = ""
) -> JSONResponse:
    """Store the photo privately and start reading it. Nothing is added to the pantry."""
    limit = get_settings().receipt_max_bytes
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise ApiError(413, "too_large", "Receipt images must be 10 MB or smaller")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise ApiError(413, "too_large", "Receipt images must be 10 MB or smaller")
        chunks.append(chunk)
    out = await service.upload(
        ctx.session,
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        data=b"".join(chunks),
        declared_type=content_type,
    )
    return JSONResponse(out.model_dump(mode="json"), status_code=202)


@router.get("/receipts", operation_id="listReceipts")
async def list_receipts(ctx: CtxDep) -> list[s.ReceiptSummary]:
    return await service.summaries(ctx.session, ctx.user_id)


@router.get("/receipts/{receipt_id}", operation_id="getReceipt")
async def get_receipt(ctx: CtxDep, receipt_id: uuid.UUID) -> s.ReceiptOut:
    return await service.view(ctx.session, receipt_id, ctx.user_id)


@router.get(
    "/receipts/{receipt_id}/image",
    operation_id="getReceiptImage",
    response_class=Response,
    responses={200: {"content": {"image/*": {}}}, 410: {"description": "image_deleted"}},
)
async def get_receipt_image(ctx: CtxDep, receipt_id: uuid.UUID) -> Response:
    data, content_type = await service.image(ctx.session, user_id=ctx.user_id, import_id=receipt_id)
    return Response(data, media_type=content_type, headers={"Cache-Control": "private, no-store"})


@router.patch("/receipts/{receipt_id}", operation_id="updateReceipt")
async def update_receipt(ctx: CtxDep, receipt_id: uuid.UUID, body: s.ReceiptPatch) -> s.ReceiptOut:
    return await service.update_receipt(
        ctx.session, household_id=ctx.household_id, user_id=ctx.user_id, import_id=receipt_id, body=body
    )


@router.patch("/receipts/{receipt_id}/lines/{line_id}", operation_id="updateReceiptLine")
async def update_receipt_line(
    ctx: CtxDep, receipt_id: uuid.UUID, line_id: uuid.UUID, body: s.LinePatch
) -> s.ReceiptOut:
    """Accept, reject or correct one proposed line."""
    return await service.update_line(
        ctx.session,
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        import_id=receipt_id,
        line_id=line_id,
        body=body,
    )


@router.post("/receipts/{receipt_id}/lines", operation_id="addReceiptLine", status_code=201)
async def add_receipt_line(ctx: CtxDep, receipt_id: uuid.UUID, body: s.LineCreate) -> s.ReceiptOut:
    """Enter a line by hand (e.g. when the photo couldn't be read)."""
    return await service.add_line(
        ctx.session, household_id=ctx.household_id, user_id=ctx.user_id, import_id=receipt_id, body=body
    )


@router.post(
    "/receipts/{receipt_id}/accept",
    operation_id="acceptReceipt",
    response_model=s.AcceptOut,
    responses={409: {"description": "lines_unreviewed, already_accepted, still_processing"}},
)
async def accept_receipt(
    ctx: CtxDep, receipt_id: uuid.UUID, body: s.AcceptRequest, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    """Add only the accepted lines to the household pantry (each a new lot)."""
    await require_active_membership(ctx.session, ctx.household_id, ctx.user_id)

    async def handler() -> tuple[int, Any]:
        return 200, await service.accept(
            ctx.session,
            household_id=ctx.household_id,
            user_id=ctx.user_id,
            import_id=receipt_id,
            body=body,
            operation_key=f"receipt:{receipt_id}",
        )

    async def rebuild(stored: Any) -> Any:
        return s.AcceptOut(
            receipt=await service.view(ctx.session, receipt_id, ctx.user_id),
            pantry_revision=stored["pantry_revision"],
            added_lots=stored["added_lots"],
        )

    # Only a reference is stored: receipt raw text never lands in `idempotency_keys` (D-119 pattern).
    return await run_idempotent(
        ctx.session,
        ctx.user_id,
        f"receipt.accept:{ctx.household_id}",
        idempotency_key,
        {"receipt_id": str(receipt_id), **body.model_dump(mode="json")},
        handler,
        stored=lambda b: {"pantry_revision": b["pantry_revision"], "added_lots": b["added_lots"]},
        rebuild=rebuild,
    )


@router.delete("/receipts/{receipt_id}", operation_id="deleteReceipt", status_code=204)
async def delete_receipt(ctx: CtxDep, receipt_id: uuid.UUID) -> Response:
    """Delete the image, raw text and lines. Stock already accepted stays in the pantry."""
    await service.delete_receipt(ctx.session, user_id=ctx.user_id, import_id=receipt_id)
    return Response(status_code=204)
