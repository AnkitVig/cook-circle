"""Download a completed data export (authenticated, owner only; never a public link)."""

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import text

from cookcircle_api import storage
from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError, not_found
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1", tags=["privacy"])


@router.get("/me/privacy-requests/{request_id}/download", operation_id="downloadExport")
async def download_export(ctx: CtxDep, request_id: uuid.UUID) -> Response:
    row = (
        await ctx.session.execute(
            text(
                "select status, result_location from app.privacy_requests"
                " where id = :r and user_id = :u and kind = 'export'"
            ),
            {"r": request_id, "u": ctx.user_id},
        )
    ).first()
    if row is None:
        raise not_found("Export")
    if row.status != "completed" or not row.result_location:
        raise ApiError(409, "export_not_ready", "Your export is still being prepared", retryable=True)
    data = await storage.get(get_settings().storage_private_bucket, row.result_location)
    return Response(
        data,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="cookcircle-export.json"'},
    )
