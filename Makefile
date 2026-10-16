# Load test against local/staging only (E09-T02).
.PHONY: load-test
load-test:
	TOKENS_FILE=$${TOKENS_FILE:-tokens.txt} API=$${API:-http://127.0.0.1:8000} k6 run tests/load/k6-pilot.js

.PHONY: setup db-setup dev api worker lint typecheck test-api test-mobile generate-client test-e2e eval-recommendations migrate seed verify

API := services/api

setup:
	corepack enable && pnpm install --frozen-lockfile
	cd $(API) && uv sync
	supabase start
	$(MAKE) db-setup

# Migrations as the owner, then the restricted API/worker logins (passwords from services/api/.env).
db-setup:
	cd $(API) && uv run alembic upgrade head
	cd $(API) && set -a && . ./.env && set +a && uv run python -m cookcircle_api.cli create-db-logins

dev:
	supabase start
	cd $(API) && uv run uvicorn cookcircle_api.main:app --reload --host 0.0.0.0 --port 8000 & \
	cd $(API) && uv run python -m cookcircle_api.worker & \
	pnpm --filter mobile start

api:
	cd $(API) && uv run uvicorn cookcircle_api.main:app --reload --host 0.0.0.0 --port 8000

worker:
	cd $(API) && uv run python -m cookcircle_api.worker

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

seed:  # starter catalog (local/test/dev only); add CNF=path/to/cnf.zip for nutrition, DEV_APPROVE=1 to auto-review locally
	cd $(API) && uv run python -m cookcircle_api.cli seed $(if $(CNF),--with-cnf $(CNF)) $(if $(DEV_APPROVE),--dev-approve-mappings)

verify: lint typecheck test-api test-mobile generate-client
	git diff --exit-code packages/api-client  # fails if the contract drifted without regeneration
