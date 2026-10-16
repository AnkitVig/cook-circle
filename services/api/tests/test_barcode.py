"""Barcode lookup (C2-A, Part 1d): GTIN validation, isolated ODbL cache (T51), attribution,
kill switch and settings gate. No real network: Open Food Facts is mocked."""

import json
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import httpx
import pytest

from cookcircle_api.common.errors import ApiError
from cookcircle_api.foods import barcode
from cookcircle_api.settings import get_settings
from tests.conftest import User
from tests.cycle2 import switch

PRODUCT = {
    "status": 1,
    "product": {
        "code": "4006381333931",
        "product_name": "Synthetic Crackers",
        "brands": "Fixture Foods, Other Brand",
        "serving_size": "30 g (5 crackers)",
        "serving_quantity": 30,
        "serving_quantity_unit": "g",
        "nutriments": {
            "energy-kcal_100g": 452,
            "proteins_100g": "9.1",
            "carbohydrates_100g": 70.25,
            "fat_100g": 14,
            "sodium_100g": 0.4,
            "sugars_100g": "",
        },
    },
}


class FakeOpenFoodFacts:
    def __init__(self, products: dict[str, Any] | None = None, fail: bool = False) -> None:
        self.products, self.fail, self.calls = products or {}, fail, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.fail:
            raise httpx.ConnectTimeout("synthetic timeout", request=request)
        code = request.url.path.rsplit("/", 1)[-1]
        if code in self.products:
            return httpx.Response(200, json=self.products[code])
        return httpx.Response(404, json={"status": 0, "status_verbose": "product not found"})


@pytest.fixture
def off(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOpenFoodFacts]:
    fake = FakeOpenFoodFacts({"4006381333931": PRODUCT})
    monkeypatch.setattr(barcode, "transport", httpx.MockTransport(fake))
    monkeypatch.setattr(get_settings(), "open_food_facts_enabled", True)
    monkeypatch.setattr(get_settings(), "open_food_facts_base_url", "https://off.test")
    yield fake


@pytest.mark.parametrize(
    ("raw", "normalised"),
    [
        ("4006381333931", "04006381333931"),  # EAN-13
        ("036000291452", "00036000291452"),  # UPC-A
        ("96385074", "00000096385074"),  # EAN-8
        ("10012345678902", "10012345678902"),  # GTIN-14
    ],
)
def test_gtin_check_digit_accepts_valid_codes(raw: str, normalised: str) -> None:
    assert barcode.normalize_gtin(raw) == normalised


@pytest.mark.parametrize(
    "raw", ["4006381333932", "12345", "40063813339311", "abcdefghijklm", "400638133393\u0661"]
)
def test_gtin_check_digit_rejects_invalid_codes(raw: str) -> None:
    with pytest.raises(ApiError) as info:
        barcode.normalize_gtin(raw)
    assert info.value.code == "invalid_gtin"


def test_normalise_keeps_missing_nutrients_null_and_converts_sodium() -> None:
    data = barcode.normalise(PRODUCT["product"])  # type: ignore[arg-type]
    assert data.nutrients["energy_kcal"] == "452"
    assert data.nutrients["sodium_mg"] == "400"
    assert data.nutrients["carb_g"] == "70.25"
    assert data.nutrients["fibre_g"] is None and data.nutrients["sugars_g"] is None  # never 0
    assert data.brand == "Fixture Foods" and data.serving_quantity == Decimal(30)


async def test_disabled_switch_or_setting_returns_barcode_unavailable(new_user, owner_sql, off) -> None:
    user: User = await new_user()
    response = await user.get("/v1/foods/barcode/4006381333931")  # switch defaults to off
    assert response.status_code == 404 and response.json()["code"] == "barcode_unavailable"
    async with switch(owner_sql, "barcode.lookup.enabled", True):
        get_settings().open_food_facts_enabled = False  # restored by monkeypatch
        response = await user.get("/v1/foods/barcode/4006381333931")
        assert response.status_code == 404 and response.json()["code"] == "barcode_unavailable"
    assert off.calls == []


async def test_t51_lookup_is_cached_in_isolation_with_attribution(new_user, owner_sql, off) -> None:
    user: User = await new_user()
    await owner_sql("delete from app.external_food_cache where gtin = '04006381333931'")
    catalog = "select (select count(*) from app.food_sources), (select count(*) from app.food_nutrients)"
    before = (await owner_sql(catalog))[0]
    async with switch(owner_sql, "barcode.lookup.enabled", True):
        first = await user.get("/v1/foods/barcode/4006381333931")
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["source"] == "open_food_facts" and body["licence"] == "ODbL"
        assert body["attribution"] == "© Open Food Facts contributors"
        assert body["cached"] is False and body["needs_confirmation"] is True
        assert body["product_name"] == "Synthetic Crackers" and body["gtin"] == "04006381333931"
        assert body["serving"] == {"description": "30 g (5 crackers)", "quantity": "30.000", "unit": "g"}
        nutrients = body["nutrients_per_100g"]
        assert Decimal(nutrients["protein_g"]) == Decimal("9.1") and nutrients["fibre_g"] is None

        request = off.calls[0]
        assert request.headers["user-agent"] == get_settings().open_food_facts_user_agent
        assert request.url.host == "off.test" and request.url.path == "/api/v2/product/4006381333931"
        assert "nutriments" in request.url.params["fields"]

        second = await user.get("/v1/foods/barcode/4006381333931")
        assert second.status_code == 200 and second.json()["cached"] is True
        assert len(off.calls) == 1  # served from our cache

    # T51: nothing from Open Food Facts reaches the core nutrition catalog.
    assert (await owner_sql(catalog))[0] == before
    rows = await owner_sql(
        "select provider, licence, attribution, status, nutrients_per_100g from app.external_food_cache"
        " where gtin = '04006381333931'"
    )
    assert len(rows) == 1
    provider, licence, attribution, status, stored = rows[0]
    assert (provider, licence, status) == ("open_food_facts", "ODbL", "found")
    assert attribution == "© Open Food Facts contributors"
    stored = stored if isinstance(stored, dict) else json.loads(stored)
    assert stored["fibre_g"] is None and stored["sodium_mg"] == "400"


async def test_unknown_product_is_404_and_negatively_cached(new_user, owner_sql, off) -> None:
    user: User = await new_user()
    await owner_sql("delete from app.external_food_cache where gtin = '00036000291452'")
    async with switch(owner_sql, "barcode.lookup.enabled", True):
        for _ in range(2):
            response = await user.get("/v1/foods/barcode/036000291452")
            assert response.status_code == 404 and response.json()["code"] == "product_not_found"
    assert len(off.calls) == 1


async def test_invalid_gtin_and_upstream_failure(new_user, owner_sql, off, monkeypatch) -> None:
    user: User = await new_user()
    await owner_sql("delete from app.external_food_cache where gtin = '00000096385074'")
    async with switch(owner_sql, "barcode.lookup.enabled", True):
        bad = await user.get("/v1/foods/barcode/4006381333932")
        assert bad.status_code == 422 and bad.json()["code"] == "invalid_gtin"
        monkeypatch.setattr(barcode, "transport", httpx.MockTransport(FakeOpenFoodFacts(fail=True)))
        down = await user.get("/v1/foods/barcode/96385074")
        assert down.status_code == 503 and down.json()["code"] == "lookup_failed"
        assert down.json()["retryable"] is True
    assert (await owner_sql("select count(*) from app.external_food_cache where gtin = '00000096385074'"))[0][
        0
    ] == 0
