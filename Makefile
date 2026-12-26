.PHONY: demo-real help up up-dev up-prod down logs ps build test lint typecheck format install e2e e2e-infra load-test smoke portal-smoke portal-build portal-test

COMPOSE ?= docker compose
COMPOSE_FILE ?= infra/docker-compose.yml
DEV_FILE ?= infra/docker-compose.dev.yml
PROD_FILE ?= infra/docker-compose.prod.yml
PY ?= python

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install uv workspace + dev deps
	uv sync

dev-setup: ## One-command dev environment bootstrap (D6)
	@echo "==> Installing Python dependencies..."
	uv sync --all-packages --all-extras
	@echo "==> Copying .env template (if missing)..."
	@test -f infra/.env || cp infra/.env.example infra/.env 2>/dev/null || echo "  (no .env.example found, skipping)"
	@echo "==> Starting infra containers..."
	$(COMPOSE) -f $(COMPOSE_FILE) up -d postgres redis minio falkordb
	@echo "==> Waiting for services to be healthy..."
	@sleep 3
	@echo "==> Installing portal dependencies..."
	@test -d portal/node_modules || (cd portal && npm install)
	@echo "==> Dev environment ready. Run 'make up-dev' for full stack."

up: ## Start base infra containers (detached)
	$(COMPOSE) -f $(COMPOSE_FILE) up -d

up-dev: ## Start infra with dev hot-reload overrides
	$(COMPOSE) -f $(COMPOSE_FILE) -f $(DEV_FILE) up -d

up-prod: ## Start infra with production network isolation (only portal host port)
	$(COMPOSE) -f $(COMPOSE_FILE) -f $(PROD_FILE) up -d

down: ## Stop infra containers
	$(COMPOSE) -f $(COMPOSE_FILE) down

build: ## Build service images
	$(COMPOSE) -f $(COMPOSE_FILE) build

logs: ## Tail infra logs
	$(COMPOSE) -f $(COMPOSE_FILE) logs -f --tail=100

ps: ## Show container status
	$(COMPOSE) -f $(COMPOSE_FILE) ps

lint: ## Run ruff on packages + services + tests
	uv run ruff check packages services deferred scripts infra/app_main.py tests

format: ## Apply ruff formatting + import sorting
	uv run ruff format packages services deferred scripts infra/app_main.py tests
	uv run ruff check --fix packages services deferred scripts infra/app_main.py tests

typecheck: ## Run mypy --strict on shared packages + services
	uv run mypy --strict packages
	uv run mypy --strict --config-file=pyproject.toml services/ingestion/src/fany_ingestion
	uv run mypy --strict --config-file=pyproject.toml services/graph/src/fany_graph
	uv run mypy --strict --config-file=pyproject.toml services/agents/src/fany_agents
	uv run mypy --strict --config-file=pyproject.toml services/models/src/fany_models
	uv run mypy --strict --config-file=pyproject.toml services/audit/src/fany_audit
	uv run mypy --strict --config-file=pyproject.toml services/output/src/fany_output
	uv run mypy --strict --config-file=pyproject.toml services/portal/src/fany_portal
	uv run mypy --strict --config-file=pyproject.toml services/dashboard/src/fany_dashboard
	uv run mypy --strict --config-file=pyproject.toml services/settings/src/fany_settings
	uv run mypy --strict --config-file=pyproject.toml services/admin/src/fany_admin
	uv run mypy --strict --config-file=pyproject.toml services/auth/src/fany_auth
	uv run mypy --strict --config-file=pyproject.toml services/billing/src/fany_billing
	uv run mypy --strict --config-file=pyproject.toml deferred/teams/src/fany_teams
	uv run mypy --strict --config-file=pyproject.toml deferred/integrations/src/fany_integrations
	uv run mypy --strict --config-file=pyproject.toml deferred/branding/src/fany_branding
	uv run mypy --strict --config-file=pyproject.toml services/notifications/src/fany_notifications
	uv run mypy --strict --config-file=pyproject.toml services/rules/src/fany_rules
	uv run mypy --strict --config-file=pyproject.toml services/diligence/src/fany_diligence

test: ## Run unit tests (skips infra/load-gated tests)
	uv run pytest tests -m "not integration and not load"

test-coverage: ## Run unit tests with 80% coverage gate (D1)
	uv run pytest tests -m "not integration and not load" --cov=packages --cov=services --cov-report=term-missing --cov-fail-under=80

test-integration: ## Run infra-gated integration tests
	REQUIRES_INFRA=1 uv run pytest tests -m integration

load-test: ## Run load/perf tests (separate from CI)
	REQUIRES_LOAD_TEST=1 uv run pytest tests -m load

demo-real: ## M9 gate: run Fany on the real Wirecard 2017/2018 PDFs, write docs/demo/wirecard_real_result.md
	uv run python scripts/demo_real_wirecard.py

e2e: ## Run end-to-end synthetic Wirecard regression suite
	REQUIRES_INFRA=1 FANY_LIVE_E2E=1 uv run pytest tests/e2e -v

e2e-infra: ## Run the full infra-gated suite against live docker compose (release gate)
	@echo "FULL_REVIEW_1 L1: production-readiness gate. Requires docker compose up + a real LLM endpoint + the Presidio container."
	REQUIRES_INFRA=1 FANY_LIVE_E2E=1 uv run pytest tests/infra tests/e2e tests/rules tests/ingestion tests/extraction tests/graph tests/audit tests/models tests/output tests/billing -v

ci: ## Run the hermetic CI gate (lint + typecheck + unit + e2e + portal)
	uv run ruff check packages services deferred scripts infra/app_main.py tests
	uv run mypy --strict packages
	uv run mypy --strict --config-file=pyproject.toml services/ingestion/src/fany_ingestion services/graph/src/fany_graph services/agents/src/fany_agents services/models/src/fany_models services/audit/src/fany_audit services/output/src/fany_output services/portal/src/fany_portal services/dashboard/src/fany_dashboard services/settings/src/fany_settings services/admin/src/fany_admin services/auth/src/fany_auth services/billing/src/fany_billing deferred/teams/src/fany_teams deferred/integrations/src/fany_integrations deferred/branding/src/fany_branding services/notifications/src/fany_notifications services/rules/src/fany_rules services/diligence/src/fany_diligence
	uv run pytest tests -m "not integration and not load" -q
	REQUIRES_INFRA=1 uv run pytest tests/e2e/test_wirecard_synthetic.py tests/e2e/test_red_flags.py -q
	cd portal && npx vitest run

smoke: ## Health of the app: the public BFF + every in-process service (inside the container)
	@echo "GET :8089/healthz (portal BFF):"; curl -fsS http://localhost:8089/healthz && echo
	@for port in 8081 8082 8084 8085 8086 8087 8088 8090 8091 8092 8093 8094 8098; do \
		printf "  :$$port "; $(COMPOSE) -f $(COMPOSE_FILE) exec -T app curl -fsS http://127.0.0.1:$$port/healthz && echo || exit 1; \
	done

portal-build: ## Build the portal SPA (Vite)
	cd portal && npm run build

portal-test: ## Run portal Vitest unit tests
	cd portal && npm run test

portal-smoke: ## Hit the portal BFF health + auth endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8089/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8089/readyz && echo
	@echo "GET /bff/health:"; curl -fsS http://localhost:8089/bff/health && echo
	@echo "POST /bff/auth/token:"; curl -fsS -X POST http://localhost:8089/bff/auth/token -H 'Content-Type: application/json' -d '{"user_id":"analyst-1","client_id":"client-7"}' && echo