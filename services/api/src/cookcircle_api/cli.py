"""Operator commands: `uv run python -m cookcircle_api.cli <command>`.

create-db-logins  Create/refresh the API and worker database logins (D-094). Passwords come
                  from API_DB_PASSWORD / WORKER_DB_PASSWORD (env or secrets dir), never from
                  migrations or the repo. Run after `alembic upgrade head`.
seed              Upsert the starter catalog by slug (local/test/dev only; D-100..D-103).
                  --with-cnf PATH imports a CNF release and proposes mappings first;
                  --dev-approve-mappings (local/test only) marks proposals reviewed ("dev-seed").
download-cnf      Download Health Canada's CNF 2015 CSV zip to var/data/ and print its SHA-256.
import-cnf PATH   Import a CNF release (zip or extracted directory); idempotent (T46).
propose-mappings  Propose ingredient -> CNF food mappings from the curated terms (never reviews).

Catalog commands use the migration (schema-owner) database URL.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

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


async def seed(args: argparse.Namespace) -> None:
    from cookcircle_api.catalog.seed import SeedRefused, run_seed

    try:
        report = await run_seed(
            get_settings().migration_database_url,
            cnf_path=Path(args.with_cnf) if args.with_cnf else None,
            dev_approve=args.dev_approve_mappings,
            release=args.release,
        )
    except SeedRefused as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(report.__dict__, indent=2, default=str))


async def download_cnf(args: argparse.Namespace) -> None:
    from cookcircle_api.catalog.importers import cnf

    path, digest = await asyncio.to_thread(cnf.download, Path(args.dest))
    print(f"{path}\nsha256 {digest}")


async def import_cnf(args: argparse.Namespace) -> None:
    from cookcircle_api.catalog.importers import cnf

    engine = create_async_engine(get_settings().migration_database_url)
    try:
        async with engine.begin() as conn:
            counts = await cnf.import_cnf(conn, Path(args.path), release=args.release)
    finally:
        await engine.dispose()
    print(json.dumps(counts.as_dict(), indent=2))


async def propose_mappings(args: argparse.Namespace) -> None:
    from cookcircle_api.catalog.seed import propose_mappings as propose

    engine = create_async_engine(get_settings().migration_database_url)
    try:
        async with engine.begin() as conn:
            count = await propose(conn, args.release)
    finally:
        await engine.dispose()
    print(f"proposed {count} mappings (review them in the admin mapping queue)")


def main() -> None:
    from cookcircle_api.catalog.importers.cnf import DEFAULT_RELEASE

    parser = argparse.ArgumentParser(prog="python -m cookcircle_api.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create-db-logins")
    p_seed = sub.add_parser("seed", help="upsert the starter catalog (never in staging/production)")
    p_seed.add_argument("--with-cnf", metavar="PATH")
    p_seed.add_argument("--dev-approve-mappings", action="store_true")
    p_seed.add_argument("--release", default=DEFAULT_RELEASE)
    p_dl = sub.add_parser("download-cnf")
    p_dl.add_argument("--dest", default="var/data")
    p_imp = sub.add_parser("import-cnf")
    p_imp.add_argument("path")
    p_imp.add_argument("--release", default=DEFAULT_RELEASE)
    p_prop = sub.add_parser("propose-mappings")
    p_prop.add_argument("--release", default=DEFAULT_RELEASE)
    args = parser.parse_args()
    if args.command == "create-db-logins":
        asyncio.run(create_db_logins())
        return
    handlers = {
        "seed": seed,
        "download-cnf": download_cnf,
        "import-cnf": import_cnf,
        "propose-mappings": propose_mappings,
    }
    asyncio.run(handlers[args.command](args))


if __name__ == "__main__":
    main()
