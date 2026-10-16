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
ml-simulate       Synthetic interactions for exercising the ML pipeline (local/test/dev only).
ml-train          Consent-filtered dataset (T44) + LambdaRank training; registers a candidate.
ml-status V S     Move model V to candidate|shadow|promoted|retired (audited).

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


def _local_only() -> None:
    if get_settings().environment not in ("local", "test", "dev"):
        raise SystemExit("this command only runs in local/test/dev environments")


async def ml_simulate(args: argparse.Namespace) -> None:
    from cookcircle_api.db import worker_session
    from cookcircle_api.ml.simulate import simulate

    _local_only()
    async with worker_session() as session:
        written = await simulate(session)
    print(f"synthetic impressions written: {written}")


async def ml_train(args: argparse.Namespace) -> None:
    """Build a consent-filtered dataset, train LambdaRank, register the model as a candidate."""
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
                "m": json.dumps(result.metrics),
                "p": str(result.artifact_path.resolve()),
            },
        )
    print(f"model {result.model_version}: {result.metrics}")


async def ml_status(args: argparse.Namespace) -> None:
    """Move a model through candidate -> shadow -> promoted -> retired (audited)."""
    from cookcircle_api.db import worker_session

    async with worker_session() as session:
        if args.status == "promoted":
            await session.execute(
                text("update app.ml_model_versions set status = 'retired' where status = 'promoted'")
            )
        await session.execute(
            text("update app.ml_model_versions set status = :s where id = :i"),
            {"s": args.status, "i": args.version},
        )
        await session.execute(
            text(
                "insert into app.audit_events (role, action, resource_type, resource_id, delta)"
                " values ('operator', 'ml.status', 'ml_model', :i, jsonb_build_object('status', cast(:s as text)))"
            ),
            {"i": args.version, "s": args.status},
        )
    print(f"{args.version} -> {args.status}")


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
    sub.add_parser("ml-simulate", help="synthetic interactions for the ML pipeline (local/test/dev only)")
    sub.add_parser("ml-train", help="build a consent-filtered dataset and train a candidate ranker")
    p_ml = sub.add_parser("ml-status", help="set a model's status")
    p_ml.add_argument("version")
    p_ml.add_argument("status", choices=["candidate", "shadow", "promoted", "retired"])
    args = parser.parse_args()
    if args.command == "create-db-logins":
        asyncio.run(create_db_logins())
        return
    handlers = {
        "seed": seed,
        "download-cnf": download_cnf,
        "import-cnf": import_cnf,
        "propose-mappings": propose_mappings,
        "ml-simulate": ml_simulate,
        "ml-train": ml_train,
        "ml-status": ml_status,
    }
    asyncio.run(handlers[args.command](args))


if __name__ == "__main__":
    main()
