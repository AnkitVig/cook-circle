"""Barcode lookup: GTIN check → our cache → Open Food Facts → normalise (C2-A, Part 1d).

Open Food Facts data is ODbL share-alike, so it is kept only in `external_food_cache` with its
licence and attribution on every row and every response. Nothing here imports or writes the core
nutrition catalog (`food_sources`, `food_nutrients`): T51. Missing nutrients stay null, never 0.
The user confirms the product and serving before anything is logged; this module only looks up.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from cookcircle_api.common.errors import ApiError
from cookcircle_api.common.ops import utcnow
from cookcircle_api.common.ratelimit import exceeded_in_own_transaction
from cookcircle_api.foods.models import ExternalFoodCache
from cookcircle_api.settings import get_settings

log = structlog.get_logger()

PROVIDER = "open_food_facts"
LICENCE = "ODbL"
ATTRIBUTION = "© Open Food Facts contributors"
NOT_FOUND_TTL = timedelta(days=1)
FIELDS = "code,product_name,brands,serving_size,serving_quantity,serving_quantity_unit,nutriments"

# Open Food Facts per-100 g keys → our nutrient codes (Part 1d) and a unit multiplier.
NUTRIENT_MAP: dict[str, tuple[str, Decimal]] = {
    "energy_kcal": ("energy-kcal_100g", Decimal(1)),
    "protein_g": ("proteins_100g", Decimal(1)),
    "carb_g": ("carbohydrates_100g", Decimal(1)),
    "fat_g": ("fat_100g", Decimal(1)),
    "fibre_g": ("fiber_100g", Decimal(1)),
    "sugars_g": ("sugars_100g", Decimal(1)),
    "sat_fat_g": ("saturated-fat_100g", Decimal(1)),
    "sodium_mg": ("sodium_100g", Decimal(1000)),  # Open Food Facts reports sodium in grams
}

# Test seam: tests install an `httpx.MockTransport`; production uses the default transport.
transport: httpx.AsyncBaseTransport | None = None


def normalize_gtin(raw: str) -> str:
    """Validate a GTIN-8/12/13/14 (mod-10 check digit) and return it zero-padded to 14 digits."""
    digits = raw.strip()
    if not digits.isascii() or not digits.isdigit() or len(digits) not in (8, 12, 13, 14):
        raise ApiError(422, "invalid_gtin", "That isn't a valid barcode number")
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    if (10 - total % 10) % 10 != check:
        raise ApiError(422, "invalid_gtin", "That barcode's check digit doesn't match")
    return digits.zfill(14)


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number < 0:
        return None
    return number


def _text(value: Any, limit: int = 200) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned[:limit] or None


@dataclass
class Normalised:
    product_name: str | None
    brand: str | None
    serving_size: str | None
    serving_quantity: Decimal | None
    serving_unit: str | None
    nutrients: dict[str, str | None] = field(default_factory=dict)


def normalise(product: dict[str, Any]) -> Normalised:
    nutriments = product.get("nutriments")
    if not isinstance(nutriments, dict):
        nutriments = {}
    nutrients: dict[str, str | None] = {}
    for code, (key, factor) in NUTRIENT_MAP.items():
        value = _decimal(nutriments.get(key))
        # Decimal strings; a missing value is null, never 0 (constitution III).
        nutrients[code] = None if value is None else format((value * factor).normalize(), "f")
    brands = _text(product.get("brands"))
    serving = _decimal(product.get("serving_quantity"))
    if serving is not None and serving >= Decimal(10_000_000):
        serving = None  # outside Numeric(10, 3): not a plausible serving
    unit = _text(product.get("serving_quantity_unit"), 10)
    return Normalised(
        product_name=_text(product.get("product_name")),
        brand=brands.split(",")[0].strip() if brands else None,
        serving_size=_text(product.get("serving_size"), 60),
        serving_quantity=serving.quantize(Decimal("0.001")) if serving is not None else None,
        serving_unit=unit if unit in ("g", "ml") else None,
        nutrients=nutrients,
    )


class LookupFailed(Exception):
    pass


async def fetch_open_food_facts(gtin: str) -> dict[str, Any] | None:
    """One product read. Returns the product, None when unknown, or raises LookupFailed."""
    settings = get_settings()
    url = f"{settings.open_food_facts_base_url.rstrip('/')}/api/v2/product/{gtin}"
    try:
        async with httpx.AsyncClient(
            timeout=settings.open_food_facts_timeout_seconds,
            transport=transport,
            headers={"User-Agent": settings.open_food_facts_user_agent, "Accept": "application/json"},
        ) as client:
            response = await client.get(url, params={"fields": FIELDS})
    except httpx.HTTPError as exc:
        raise LookupFailed(type(exc).__name__) from exc
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise LookupFailed(f"status {response.status_code}")
    try:
        data = response.json()
    except ValueError as exc:
        raise LookupFailed("invalid json") from exc
    if not isinstance(data, dict) or data.get("status") != 1 or not isinstance(data.get("product"), dict):
        return None
    product: dict[str, Any] = data["product"]
    return product


def source_url(gtin: str) -> str:
    return f"{get_settings().open_food_facts_base_url.rstrip('/')}/product/{gtin}"


async def lookup(session: AsyncSession, user_id: uuid.UUID, raw_gtin: str) -> tuple[ExternalFoodCache, bool]:
    """(cache row, served from cache). Raises 404 product_not_found or 503 lookup_failed."""
    gtin = normalize_gtin(raw_gtin)
    now = utcnow()
    row = (
        await session.execute(
            select(ExternalFoodCache).where(
                ExternalFoodCache.gtin == gtin, ExternalFoodCache.provider == PROVIDER
            )
        )
    ).scalar_one_or_none()
    if row is not None and row.expires_at > now:
        if row.status == "not_found":
            raise ApiError(404, "product_not_found", "We couldn't find that product", "Enter it manually.")
        return row, True

    # Rate limits are counted in their own short transactions, so no lock is held during the call.
    if await exceeded_in_own_transaction("barcode.lookup", str(user_id), user_id=user_id):
        raise ApiError(
            429, "rate_limited", "Too many barcode lookups, please try again later", retryable=True
        )
    if await exceeded_in_own_transaction("openfoodfacts.global", "all", user_id=user_id):
        raise ApiError(
            503, "lookup_failed", "Barcode lookup is busy", "Enter the food manually.", retryable=True
        )
    started = utcnow()
    try:
        # Query with the digits as scanned (EAN-8 / UPC-A / EAN-13); the cache key is GTIN-14.
        product = await fetch_open_food_facts(raw_gtin.strip())
    except LookupFailed as exc:
        log.warning("barcode.lookup_failed", provider=PROVIDER, reason=str(exc))
        raise ApiError(
            503,
            "lookup_failed",
            "Barcode lookup isn't working right now",
            "Enter the food manually.",
            retryable=True,
        ) from exc
    log.info(
        "barcode.lookup",
        provider=PROVIDER,
        found=product is not None,
        latency_ms=int((utcnow() - started).total_seconds() * 1000),
    )

    fresh = utcnow()
    if row is None:
        # Two first-time lookups at once: both upsert the same (gtin, provider) row.
        await session.execute(
            pg_insert(ExternalFoodCache)
            .values(
                gtin=gtin,
                provider=PROVIDER,
                licence=LICENCE,
                attribution=ATTRIBUTION,
                status="not_found",
                expires_at=fresh,
            )
            .on_conflict_do_nothing(index_elements=["gtin", "provider"])
        )
        row = (
            await session.execute(
                select(ExternalFoodCache)
                .where(ExternalFoodCache.gtin == gtin, ExternalFoodCache.provider == PROVIDER)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
    row.licence, row.attribution, row.source_url = LICENCE, ATTRIBUTION, source_url(gtin)
    row.fetched_at = fresh
    if product is None:
        row.status = "not_found"
        row.product_name = row.brand = row.serving_size = row.serving_unit = None
        row.serving_quantity = None
        row.nutrients_per_100g = {}
        row.expires_at = fresh + NOT_FOUND_TTL
        await session.flush()
        raise _not_found_after_commit()
    data = normalise(product)
    row.status = "found"
    row.product_name, row.brand = data.product_name, data.brand
    row.serving_size, row.serving_quantity, row.serving_unit = (
        data.serving_size,
        data.serving_quantity,
        data.serving_unit,
    )
    row.nutrients_per_100g = data.nutrients
    row.expires_at = fresh + timedelta(days=get_settings().external_food_cache_days)
    await session.flush()
    return row, False


class NotFoundCached(ApiError):
    """404 whose negative-cache write must still commit (returned, not raised, by the route)."""


def _not_found_after_commit() -> NotFoundCached:
    return NotFoundCached(404, "product_not_found", "We couldn't find that product", "Enter it manually.")
