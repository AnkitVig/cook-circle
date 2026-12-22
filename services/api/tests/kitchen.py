"""Synthetic catalog fixtures for pantry, cooking and intake tests (no seed module).

Figures are fictional contract fixtures, not real nutrition.
"""

import json
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from tests.conftest import User

SNAPSHOT: dict[str, Any] = {
    "basis": "per_serving",
    "servings": 2,
    "status": "complete",
    "nutrients": {
        "energy_kcal": {"value": "512.38", "display": "510"},
        "protein_g": {"value": "28.41", "display": "28"},
        "carb_g": {"value": "63.07", "display": "63"},
        "fat_g": {"value": "16.22", "display": "16"},
        "fibre_g": None,
    },
    "missing": ["fibre_g"],
    "assumptions": ["Chickpeas drained"],
    "sources": [{"provider": "CNF", "version": "fixture"}],
}


@dataclass
class Catalog:
    spinach: str
    chickpeas: str
    salt: str
    recipe_id: str
    version_id: str


async def make_catalog(
    owner_sql: Any, *, yield_servings: int = 2, snapshot: dict[str, Any] | None = SNAPSHOT
) -> Catalog:
    """Two reviewed ingredients plus a staple, and a published recipe: per `yield_servings`
    servings it uses 200 g spinach, 240 g chickpeas and 5 g salt."""
    tag = uuid.uuid4().hex[:8]
    ids = {}
    for name, unit, staple, use_soon in (
        ("spinach", "g", False, 5),
        ("chickpeas", "g", False, None),
        ("salt", "g", True, None),
    ):
        rows = await owner_sql(
            "insert into app.ingredients (slug, canonical_name, category, emoji, default_unit, is_staple,"
            " use_soon_days, review_status) values (:slug, :name, 'produce', null, :unit, :staple, :soon,"
            " 'reviewed') returning id",
            {"slug": f"{name}-{tag}", "name": name.title(), "unit": unit, "staple": staple, "soon": use_soon},
        )
        ids[name] = str(rows[0][0])
    recipe_id = str(
        (
            await owner_sql(
                "insert into app.recipes (slug, owner_type, status, trust_tier, published_at)"
                " values (:slug, 'catalog', 'published', 3, now()) returning id",
                {"slug": f"chana-saag-{tag}"},
            )
        )[0][0]
    )
    version_id = str(
        (
            await owner_sql(
                "insert into app.recipe_versions (recipe_id, version_number, title, emoji, cuisine, steps,"
                " yield_servings, time_minutes, nutrition_snapshot, review_state)"
                " values (:r, 1, 'Chana saag', null, 'indian', array['Cook'], :y, 25,"
                " cast(:snap as jsonb), 'reviewed') returning id",
                {"r": recipe_id, "y": yield_servings, "snap": json.dumps(snapshot) if snapshot else None},
            )
        )[0][0]
    )
    for position, (name, amount) in enumerate((("spinach", "200"), ("chickpeas", "240"), ("salt", "5"))):
        await owner_sql(
            "insert into app.recipe_ingredients (recipe_version_id, position, ingredient_id, amount, unit)"
            " values (:v, :p, :i, :a, 'g')",
            {"v": version_id, "p": position, "i": ids[name], "a": Decimal(amount)},
        )
    await owner_sql(
        "update app.recipes set current_version_id = :v where id = :r", {"v": version_id, "r": recipe_id}
    )
    return Catalog(ids["spinach"], ids["chickpeas"], ids["salt"], recipe_id, version_id)


async def join_household(owner: User, member: User) -> None:
    code = (await owner.post("/v1/household/invites", json={"email": "member@example.com"})).json()["code"]
    response = await member.post("/v1/invites/accept", json={"code": code})
    assert response.status_code == 200, response.text


async def add(user: User, *items: dict[str, Any], key: str | None = None) -> Any:
    headers = {"Idempotency-Key": key} if key else {}
    response = await user.post("/v1/pantry/items", json={"items": list(items)}, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


async def lot_of(user: User, lot_id: str) -> dict[str, Any]:
    lots = (await user.get("/v1/pantry")).json()["lots"]
    return next(lot for lot in lots if lot["id"] == lot_id)


def dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


async def count(owner_sql: Any, sql: str, params: dict[str, Any]) -> int:
    return int((await owner_sql(sql, params))[0][0])


async def make_impression(owner_sql: Any, user: User, cat: Catalog) -> str:
    """A recommendation impression shown to `user` (synthetic; E05 will create these for real)."""
    hid = (await user.get("/v1/household")).json()["id"]
    session_id = (
        await owner_sql(
            "insert into app.recommendation_sessions (user_id, household_id, mode, context, context_hash,"
            " pantry_revision, catalog_version, policy_version, ranking_mode, expires_at)"
            " values (:u, :h, 'allow_missing', '{}'::jsonb, 'x', 0, 'test', 'test', 'deterministic',"
            " now() + interval '1 hour') returning id",
            {"u": str(user.id), "h": hid},
        )
    )[0][0]
    return str(
        (
            await owner_sql(
                "insert into app.recommendation_impressions (session_id, user_id, recipe_id, recipe_version_id,"
                " row_key, rank, source, score, features, explanation_facts)"
                " values (:s, :u, :r, :v, 'today', 1, 'pantry', 1, '{}'::jsonb, '{}'::jsonb) returning id",
                {"s": session_id, "u": str(user.id), "r": cat.recipe_id, "v": cat.version_id},
            )
        )[0][0]
    )
