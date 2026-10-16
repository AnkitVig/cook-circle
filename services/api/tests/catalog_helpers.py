"""Shared catalog fixtures (registered from conftest via `pytest_plugins`).

The starter catalog is seeded once per test session with the synthetic CNF fixture in
`tests/fixtures/cnf/` and dev-approved mappings, exactly like `cli seed --with-cnf ...
--dev-approve-mappings`. Tests that mutate mappings use their own ingredients.
"""

import uuid
from pathlib import Path
from typing import Any

import pytest_asyncio
from httpx import AsyncClient

from tests.conftest import User

CNF_FIXTURE = Path(__file__).parent / "fixtures" / "cnf"


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def seeded_catalog(database: dict[str, str], configure: None) -> Any:
    from cookcircle_api.catalog.seed import run_seed

    return await run_seed(database["MIGRATION_DATABASE_URL"], cnf_path=CNF_FIXTURE, dev_approve=True)


@pytest_asyncio.fixture(loop_scope="session")
async def staff(client: AsyncClient, owner_sql: Any, seeded_catalog: Any):
    """Factory for staff users: `await staff("editor")`, optionally with `aal="aal1"`."""

    async def make(*roles: str, aal: str = "aal2") -> User:
        user = User(client, aal=aal)
        assert (await user.get("/v1/me")).status_code == 200
        for role in roles:
            await owner_sql(
                "insert into app.staff_roles (user_id, role) values (:u, :r)", {"u": str(user.id), "r": role}
            )
        return user

    return make


@pytest_asyncio.fixture(loop_scope="session")
async def catalog_ids(owner_sql: Any, seeded_catalog: Any) -> dict[str, Any]:
    """Seeded ingredient ids by slug, food ids by description and the starter rights id."""
    ingredients = {r[0]: r[1] for r in await owner_sql("select slug, id from app.ingredients")}
    foods = {
        r[0]: r[1]
        for r in await owner_sql(
            "select description, id from app.food_sources where provider = 'CNF' and data_version = 'CNF-2015'"
        )
    }
    rights = (await owner_sql("select id from app.content_rights where owner = 'CookCircle'"))[0][0]
    return {"ingredients": ingredients, "foods": foods, "rights": rights}


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"
