.PHONY: setup dev lint typecheck test-api test-mobile generate-client test-e2e eval-recommendations migrate seed verify

API := services/api

setup:
	corepack enable && pnpm install --frozen-lockfile
	cd $(API) && uv sync
	supabase start
	cd $(API) && uv run alembic upgrade head

dev:
	supabase start
	cd $(API) && uv run uvicorn cookcircle_api.main:app --reload --port 8000 & \
	pnpm --filter mobile start

lint:
	cd $(API) && uv run ruff check . && uv run ruff format --check .
	pnpm -r lint

typecheck:
	cd $(API) && uv run mypy
	pnpm -r typecheck

test-api:
	cd $(API) && uv run pytest -q

test-mobile:
	pnpm --filter mobile test

generate-client:
	cd $(API) && uv run python -m cookcircle_api.export_openapi > ../../packages/api-client/openapi.json
	pnpm --filter api-client exec openapi-ts -i openapi.json -o src/generated

test-e2e:
	maestro test tests/e2e

eval-recommendations:
	@echo "eval-recommendations: no benchmark yet (lands with 005-goals-recommendations)"

migrate:
	cd $(API) && uv run alembic upgrade head

seed:
	@echo "seed: no domain tables yet; fixtures land with 001-identity-household and 003-catalog-nutrition"

verify: lint typecheck test-api test-mobile generate-client
	git diff --exit-code packages/api-client  # fails if the contract drifted without regeneration
