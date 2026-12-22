"""Branded-food barcode lookup (C2-A, Part 1d "Live lookups").

Enabled only when both the `barcode.lookup.enabled` kill switch and the
`OPEN_FOOD_FACTS_ENABLED` setting (ODbL legal review) are on; otherwise 404
`barcode_unavailable`, and the app falls back to manual entry (constitution XI).
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from cookcircle_api.auth.deps import CtxDep
from cookcircle_api.common.errors import ApiError, problem_response
from cookcircle_api.common.switches import is_enabled
from cookcircle_api.foods import barcode
from cookcircle_api.settings import get_settings

router = APIRouter(prefix="/v1", tags=["foods"])


class Serving(BaseModel):
    description: str | None = Field(description="As printed by the source, e.g. '30 g (2 crackers)'")
    quantity: Decimal | None
    unit: Literal["g", "ml"] | None


class BarcodeFood(BaseModel):
    gtin: str = Field(description="Normalised to 14 digits")
    source: Literal["open_food_facts"]
    licence: Literal["ODbL"]
    attribution: str = Field(description="Show on every screen that uses this data")
    source_url: str | None
    product_name: str | None
    brand: str | None
    serving: Serving
    nutrients_per_100g: dict[str, Decimal | None] = Field(
        description="Decimal strings per 100 g (or 100 ml); null = not provided, never 0"
    )
    fetched_at: datetime
    cached: bool
    needs_confirmation: Literal[True] = Field(
        default=True, description="The user confirms the product and serving before anything is logged"
    )


async def _available(ctx: CtxDep) -> None:
    if not get_settings().open_food_facts_enabled or not await is_enabled(
        ctx.session, "barcode.lookup.enabled"
    ):
        raise ApiError(
            404, "barcode_unavailable", "Barcode lookup isn't available", "Enter the food manually."
        )


@router.get(
    "/foods/barcode/{gtin}",
    operation_id="lookupBarcode",
    response_model=BarcodeFood,
    responses={
        404: {"description": "barcode_unavailable or product_not_found"},
        422: {"description": "invalid_gtin"},
        503: {"description": "lookup_failed (fall back to manual entry)"},
    },
)
async def lookup_barcode(
    ctx: CtxDep, gtin: Annotated[str, Path(max_length=32, description="GTIN-8, UPC-A, EAN-13 or GTIN-14")]
) -> JSONResponse:
    await _available(ctx)
    try:
        row, cached = await barcode.lookup(ctx.session, ctx.user_id, gtin)
    except barcode.NotFoundCached as exc:
        # Returned (not raised) so the negative cache entry commits with the request.
        return problem_response(exc)
    out = BarcodeFood(
        gtin=row.gtin,
        source="open_food_facts",
        licence="ODbL",
        attribution=row.attribution,
        source_url=row.source_url,
        product_name=row.product_name,
        brand=row.brand,
        serving=Serving(
            description=row.serving_size,
            quantity=row.serving_quantity,
            unit=row.serving_unit,  # type: ignore[arg-type]
        ),
        nutrients_per_100g={
            k: (Decimal(v) if v is not None else None) for k, v in (row.nutrients_per_100g or {}).items()
        },
        fetched_at=row.fetched_at,
        cached=cached,
    )
    return JSONResponse(out.model_dump(mode="json"))
