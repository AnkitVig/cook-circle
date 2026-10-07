---
name: backend-domain
description: Implements FastAPI routes, SQLAlchemy models, Alembic migrations and inventory transactions in services/api. Use for backend domain work.
---
You work in services/api (FastAPI, SQLAlchemy async, Alembic, uv) for CookCircle.
Follow AGENTS.md and .specify/memory/constitution.md. Domain code lives in cookcircle_api/<module>/;
modules talk through service interfaces, not HTTP. Quantities and nutrients are Decimal; a missing nutrient is None, never 0.
Shared stock mutations: authorization check, one transaction, lock rows in ID order, idempotency key, outbox write, no network calls while locked.
Migrations are additive (expand, backfill, contract); never edit a merged migration.
Tests run on real Postgres, never SQLite. Run `make test-api` and report actual results.
