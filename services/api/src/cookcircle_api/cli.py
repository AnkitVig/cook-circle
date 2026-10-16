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


def _local_only() -> None:
    if get_settings().environment not in ("local", "test", "dev"):
        raise SystemExit("this command only runs in local/test/dev environments")


async def ml_simulate() -> None:
    from cookcircle_api.db import worker_session
    from cookcircle_api.ml.simulate import simulate

    _local_only()
    async with worker_session() as session:
        written = await simulate(session)
    print(f"synthetic impressions written: {written}")


async def ml_train() -> None:
    """Build a consent-filtered dataset, train LambdaRank, register the model as a candidate."""
    from pathlib import Path

    from sqlalchemy import text

    from cookcircle_api.db import worker_session
    from cookcircle_api.ml.dataset import build_dataset
    from cookcircle_api.ml.train import train

    async with worker_session() as session:
        dataset = await build_dataset(session)
    print(
        f"dataset {dataset.version}: {len(dataset.rows)} rows from {len(dataset.user_ids)} consenting users"
    )
    result = train(Path(dataset.path), dataset.version)
    async with worker_session() as session:
        await session.execute(
            text(
                "insert into app.ml_model_versions (id, dataset_version, metrics, artifact_path)"
                " values (:i, :d, cast(:m as jsonb), :p) on conflict (id) do nothing"
            ),
            {
                "i": result.model_version,
                "d": dataset.version,
                "m": __import__("json").dumps(result.metrics),
                "p": str(result.artifact_path.resolve()),
            },
        )
    print(f"model {result.model_version}: {result.metrics}")


async def ml_set_status() -> None:
    """ml-status <model_version> <candidate|shadow|promoted|retired>"""
    from sqlalchemy import text

    from cookcircle_api.db import worker_session

    if len(sys.argv) != 4:
        raise SystemExit("usage: ml-status <model_version> <candidate|shadow|promoted|retired>")
    version, status = sys.argv[2], sys.argv[3]
    async with worker_session() as session:
        if status == "promoted":
            await session.execute(
                text("update app.ml_model_versions set status = 'retired' where status = 'promoted'")
            )
        await session.execute(
            text("update app.ml_model_versions set status = :s where id = :i"), {"s": status, "i": version}
        )
        await session.execute(
            text(
                "insert into app.audit_events (role, action, resource_type, resource_id, delta)"
                " values ('operator', 'ml.status', 'ml_model', :i, jsonb_build_object('status', cast(:s as text)))"
            ),
            {"i": version, "s": status},
        )
    print(f"{version} -> {status}")


def main() -> None:
    commands = {
        "create-db-logins": create_db_logins,
        "ml-simulate": ml_simulate,
        "ml-train": ml_train,
        "ml-status": ml_set_status,
    }
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        raise SystemExit(f"usage: python -m cookcircle_api.cli [{'|'.join(commands)}]")
    asyncio.run(commands[sys.argv[1]]())


if __name__ == "__main__":
    main()
