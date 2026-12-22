"""Synthetic fixtures for Cycle 3 community tests (switches, profiles, cooks, media, scanning).

All data is synthetic. Watch-list terms used by tests are made-up placeholders, never a real list.
"""

import json
import uuid
from collections.abc import Iterable
from typing import Any

from tests.conftest import User
from tests.kitchen import SNAPSHOT, Catalog, make_catalog

SWITCHES = ("social.enabled", "social.posting.enabled", "social.for_you.enabled", "ugc.recipes.enabled")
FAKE_WATCHLIST = "zzfastword,qq purge phrase,thinzzspo"


async def set_switches(owner_sql: Any, enabled: bool, keys: Iterable[str] = SWITCHES) -> None:
    from cookcircle_api.common.switches import reset_cache

    for key in keys:
        await owner_sql(
            "insert into app.feature_switches (key, enabled, reason) values (:k, :e, 'test')"
            " on conflict (key) do update set enabled = excluded.enabled",
            {"k": key, "e": enabled},
        )
    reset_cache()


def handle(prefix: str = "cook") -> str:
    return f"{prefix[:12]}_{uuid.uuid4().hex[:8]}"


async def with_profile(user: User, *, private: bool = False, name: str | None = None) -> str:
    h = handle()
    response = await user.post(
        "/v1/me/public-profile",
        json={"handle": h, "display_name": name or f"Cook {h[-4:]}", "is_private": private},
    )
    assert response.status_code == 201, response.text
    return h


async def member(new_user: Any, *, private: bool = False, name: str | None = None) -> tuple[User, str]:
    user: User = await new_user()
    return user, await with_profile(user, private=private, name=name)


async def household_id(user: User) -> str:
    return str((await user.get("/v1/household")).json()["id"])


async def cook_event(owner_sql: Any, user: User, cat: Catalog | None = None) -> str:
    """A confirmed cook in the user's household (synthetic; cooking has its own tests)."""
    cat = cat or await make_catalog(owner_sql)
    rows = await owner_sql(
        "insert into app.cook_events (household_id, actor_id, recipe_version_id, servings_made,"
        " portions_remaining, nutrition_snapshot, status, operation_key)"
        " values (:h, :u, :v, 2, 2, cast(:s as jsonb), 'confirmed', :k) returning id",
        {
            "h": await household_id(user),
            "u": str(user.id),
            "v": cat.version_id,
            "s": json.dumps(SNAPSHOT),
            "k": f"test:{uuid.uuid4()}",
        },
    )
    return str(rows[0][0])


async def media(owner_sql: Any, user: User, scan_state: str = "published") -> str:
    rows = await owner_sql(
        "insert into app.media_assets (owner_user_id, purpose, storage_key, content_type, visibility, scan_state)"
        " values (:u, 'post', :k, 'image/webp', 'public', :s) returning id",
        {"u": str(user.id), "k": f"test/{uuid.uuid4()}.webp", "s": scan_state},
    )
    return str(rows[0][0])


async def post(user: User, cook_id: str, **body: Any) -> dict[str, Any]:
    response = await user.post("/v1/posts", json={"cook_event_id": cook_id, "visibility": "public", **body})
    assert response.status_code == 201, response.text
    return dict(response.json())


async def follow(user: User, target_handle: str) -> str:
    response = await user.put(f"/v1/follows/{target_handle}")
    assert response.status_code == 200, response.text
    return str(response.json()["status"])


NUTRIENT_KEYS = {
    "macros",
    "macro_snapshot",
    "nutrition",
    "nutrition_snapshot",
    "nutrients",
    "energy_kcal",
    "protein_g",
    "carb_g",
    "fat_g",
    "kcal",
}
PRIVATE_KEYS = {
    "intake",
    "intake_entries",
    "targets",
    "target",
    "nutrition_targets",
    "weight",
    "weight_kg",
    "body_weight",
    "pantry",
    "household",
    "household_id",
    "cook_event_id",
    "consumed_at",
    "portions",
}


def keys_in(value: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(value, dict):
        for k, v in value.items():
            out.add(str(k))
            out |= keys_in(v)
    elif isinstance(value, list):
        for v in value:
            out |= keys_in(v)
    return out


def leaf_values(value: Any) -> list[Any]:
    if isinstance(value, dict):
        return [x for v in value.values() for x in leaf_values(v)]
    if isinstance(value, list):
        return [x for v in value for x in leaf_values(v)]
    return [value]


async def age_existing_posts(owner_sql: Any) -> None:
    """Move earlier tests' posts out of the 7/14-day windows so ranked sections are deterministic."""
    await owner_sql(
        "update app.public_activities set created_at = created_at - interval '30 days'"
        " where created_at > now() - interval '15 days'"
    )


def random_steps(n: int = 2) -> list[str]:
    return [" ".join(uuid.uuid4().hex[i : i + 6] for i in range(0, 30, 6)) for _ in range(n)]


async def public_recipe(owner_sql: Any, user: User, *, tier: int = 2) -> str:
    """A community recipe that passed the Tier 2 checks (synthetic text, mapped ingredients)."""
    from cookcircle_api.worker import drain

    await make_catalog(owner_sql)
    created = await user.post(
        "/v1/ugc/recipes",
        json={
            "title": f"Saag {uuid.uuid4().hex[:6]}",
            "steps": random_steps(),
            "yield_servings": 2,
            "time_minutes": 20,
            "ingredient_lines": ["200 g spinach", "240 g chickpeas"],
        },
    )
    assert created.status_code == 201, created.text
    recipe_id = str(created.json()["id"])
    raised = await user.put(f"/v1/ugc/recipes/{recipe_id}/tier", json={"tier": tier})
    assert raised.status_code == 200, raised.text
    await drain()
    state = await owner_sql("select trust_tier from app.recipes where id = :r", {"r": recipe_id})
    assert state[0][0] == tier
    return recipe_id
