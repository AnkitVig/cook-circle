"""Operator commands: `uv run python -m cookcircle_api.cli <command>`.

create-db-logins  Create/refresh the API and worker database logins (D-094). Passwords come
                  from API_DB_PASSWORD / WORKER_DB_PASSWORD (env or secrets dir), never from
                  migrations or the repo. Run after `alembic upgrade head`.
"""

import asyncio
import os
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from cookcircle_api.settings import get_settings


def _secret(name: str) -> str:
    value = os.environ.get(name)
    secrets_dir = os.environ.get("COOKCIRCLE_SECRETS_DIR")
    if not value and secrets_dir:
        path = os.path.join(secrets_dir, name.lower())
        if os.path.isfile(path):
            with open(path) as fh:
                value = fh.read().strip()
    if not value:
        raise SystemExit(f"{name} is not set (environment or secrets dir)")
    if len(value) < 12 and get_settings().environment not in ("local", "test"):
        raise SystemExit(f"{name} must be at least 12 characters outside local/test")
    return value


async def create_db_logins() -> None:
    api_password = _secret("API_DB_PASSWORD")
    worker_password = _secret("WORKER_DB_PASSWORD")
    engine = create_async_engine(get_settings().migration_database_url)
    async with engine.begin() as conn:
        for role, group, password, extra in (
            ("cookcircle_api", "cookcircle_app", api_password, "nobypassrls"),
            ("cookcircle_worker", "cookcircle_worker_grp", worker_password, "bypassrls"),
        ):
            exists = (
                await conn.execute(text("select 1 from pg_roles where rolname = :r"), {"r": role})
            ).first()
            verb = "alter" if exists else "create"
            # Role names are constants above; the password is passed as a quoted literal.
            quoted = (await conn.execute(text("select quote_literal(:p)"), {"p": password})).scalar_one()
            await conn.execute(text(f"{verb} role {role} login {extra} password {quoted}"))
            await conn.execute(text(f"grant {group} to {role}"))
    await engine.dispose()
    print("database logins ready: cookcircle_api (RLS enforced), cookcircle_worker (worker only)")


def main() -> None:
    commands = {"create-db-logins": create_db_logins}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        raise SystemExit(f"usage: python -m cookcircle_api.cli [{'|'.join(commands)}]")
    asyncio.run(commands[sys.argv[1]]())


if __name__ == "__main__":
    main()
