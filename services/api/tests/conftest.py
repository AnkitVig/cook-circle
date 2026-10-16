"""Real-Postgres test harness (constitution VII).

A throwaway Postgres 17 container gets the real migrations and the real restricted logins,
and tokens are signed with a test ES256 key published through a static JWKS.
"""

import json
import os
import subprocess
import sys
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import ASGITransport, AsyncClient
from jwt.algorithms import ECAlgorithm
from testcontainers.postgres import PostgresContainer

# Hermetic settings: ignore any local services/api/.env (SMTP, Supabase keys, ...).
os.environ["COOKCIRCLE_ENV_FILE"] = os.devnull

pytest_plugins = ["tests.catalog_helpers"]

API_DIR = Path(__file__).resolve().parents[1]
ISSUER = "http://test.local/auth/v1"
KID = "test-key-1"
_PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())


def _jwks() -> str:
    jwk = json.loads(ECAlgorithm.to_jwk(_PRIVATE_KEY.public_key()))
    jwk.update({"kid": KID, "use": "sig", "alg": "ES256"})
    return json.dumps({"keys": [jwk]})


def make_token(
    user_id: uuid.UUID,
    *,
    aal: str = "aal1",
    email: str | None = None,
    expires_in: int = 3600,
    audience: str = "authenticated",
    issuer: str = ISSUER,
    kid: str = KID,
    extra: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    claims = {
        "sub": str(user_id),
        "aud": audience,
        "iss": issuer,
        "iat": now,
        "exp": now + expires_in,
        "role": "authenticated",
        "aal": aal,
        "email": email or f"{user_id.hex[:8]}@example.com",
        **(extra or {}),
    }
    return jwt.encode(claims, _PRIVATE_KEY, algorithm="ES256", headers={"kid": kid})


@pytest.fixture(scope="session")
def database() -> Iterator[dict[str, str]]:
    with PostgresContainer("postgres:17-alpine", driver="asyncpg") as pg:
        owner_url = pg.get_connection_url()
        host_part = owner_url.split("@", 1)[1]
        env = {
            **os.environ,
            "ENVIRONMENT": "test",
            "MIGRATION_DATABASE_URL": owner_url,
            "API_DB_PASSWORD": "test-api-password",
            "WORKER_DB_PASSWORD": "test-worker-password",
        }
        for cmd in (
            ["alembic", "upgrade", "head"],
            [sys.executable, "-m", "cookcircle_api.cli", "create-db-logins"],
        ):
            subprocess.run(
                ["uv", "run", *cmd] if cmd[0] == "alembic" else cmd,
                cwd=API_DIR,
                env=env,
                check=True,
                capture_output=True,
            )
        urls = {
            "MIGRATION_DATABASE_URL": owner_url,
            "DATABASE_URL": f"postgresql+asyncpg://cookcircle_api:test-api-password@{host_part}",
            "WORKER_DATABASE_URL": f"postgresql+asyncpg://cookcircle_worker:test-worker-password@{host_part}",
        }
        yield urls


@pytest.fixture(scope="session", autouse=True)
def configure(database: dict[str, str]) -> Iterator[None]:
    os.environ.update(
        {
            **database,
            "ENVIRONMENT": "test",
            "JWT_JWKS_JSON": _jwks(),
            "JWT_ISSUER": ISSUER,
            "SUPABASE_URL": "http://test.local",
        }
    )
    from cookcircle_api.auth.jwt import reset_jwks_cache
    from cookcircle_api.settings import get_settings

    get_settings.cache_clear()
    reset_jwks_cache()
    yield


@pytest_asyncio.fixture(loop_scope="session")
async def client() -> AsyncIterator[AsyncClient]:
    from cookcircle_api.common.switches import reset_cache
    from cookcircle_api.main import create_app

    reset_cache()
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


class User:
    """A signed-in test user with helpers for authenticated requests."""

    def __init__(self, client: AsyncClient, *, aal: str = "aal1") -> None:
        self.id = uuid.uuid4()
        self.client = client
        self.aal = aal

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {make_token(self.id, aal=self.aal)}"}

    async def get(self, url: str, **kw: Any):
        return await self.client.get(url, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    async def post(self, url: str, **kw: Any):
        headers = {**self.headers, "Idempotency-Key": str(uuid.uuid4()), **kw.pop("headers", {})}
        return await self.client.post(url, headers=headers, **kw)

    async def put(self, url: str, **kw: Any):
        return await self.client.put(url, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    async def patch(self, url: str, **kw: Any):
        return await self.client.patch(url, headers={**self.headers, **kw.pop("headers", {})}, **kw)

    async def delete(self, url: str, **kw: Any):
        return await self.client.delete(url, headers={**self.headers, **kw.pop("headers", {})}, **kw)


@pytest_asyncio.fixture(loop_scope="session")
async def new_user(client: AsyncClient):
    async def make(aal: str = "aal1") -> User:
        user = User(client, aal=aal)
        assert (await user.get("/v1/me")).status_code == 200
        return user

    return make


@pytest_asyncio.fixture(loop_scope="session")
async def owner_sql(database: dict[str, str]):
    """Run SQL as the schema owner (test setup only, e.g. granting staff roles)."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(database["MIGRATION_DATABASE_URL"])

    async def run(sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        async with engine.begin() as conn:
            result = await conn.execute(text(sql), params or {})
            return list(result.fetchall()) if result.returns_rows else []

    yield run
    await engine.dispose()
