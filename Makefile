.PHONY: help up up-dev up-prod down logs ps build test lint typecheck format install e2e e2e-infra load-test smoke graph-smoke agents-smoke models-smoke audit-smoke output-smoke dashboard-smoke settings-smoke admin-smoke auth-smoke billing-smoke portal-smoke portal-build portal-test teams-smoke integrations-smoke branding-smoke notifications-smoke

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
	uv run ruff check packages services tests

format: ## Apply ruff formatting + import sorting
	uv run ruff format packages services tests
	uv run ruff check --fix packages services tests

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
	uv run mypy --strict --config-file=pyproject.toml services/teams/src/fany_teams
	uv run mypy --strict --config-file=pyproject.toml services/integrations/src/fany_integrations
	uv run mypy --strict --config-file=pyproject.toml services/branding/src/fany_branding
	uv run mypy --strict --config-file=pyproject.toml services/notifications/src/fany_notifications
	uv run mypy --strict --config-file=pyproject.toml services/rules/src/fany_rules

test: ## Run unit tests (skips infra/load-gated tests)
	uv run pytest tests -m "not integration and not load"

test-coverage: ## Run unit tests with 80% coverage gate (D1)
	uv run pytest tests -m "not integration and not load" --cov=packages --cov=services --cov-report=term-missing --cov-fail-under=80

test-integration: ## Run infra-gated integration tests
	REQUIRES_INFRA=1 uv run pytest tests -m integration

load-test: ## Run load/perf tests (separate from CI)
	REQUIRES_LOAD_TEST=1 uv run pytest tests -m load

e2e: ## Run end-to-end Wirecard suite (M9 gate)
	REQUIRES_INFRA=1 uv run pytest tests/e2e -v

e2e-infra: ## Run the full infra-gated suite against live docker compose (release gate)
	@echo "FULL_REVIEW_1 L1: production-readiness gate. Requires docker compose up + a real LLM endpoint + the Presidio container."
	REQUIRES_INFRA=1 uv run pytest tests/infra tests/e2e tests/rules tests/ingestion tests/extraction tests/graph tests/audit tests/models tests/output tests/billing -v

ci: ## Run the hermetic CI gate (lint + typecheck + unit + e2e + portal)
	uv run ruff check packages services tests
	uv run mypy --strict packages
	uv run mypy --strict --config-file=pyproject.toml services/ingestion/src/fany_ingestion services/graph/src/fany_graph services/agents/src/fany_agents services/models/src/fany_models services/audit/src/fany_audit services/output/src/fany_output services/portal/src/fany_portal services/dashboard/src/fany_dashboard services/settings/src/fany_settings services/admin/src/fany_admin services/auth/src/fany_auth services/billing/src/fany_billing services/teams/src/fany_teams services/integrations/src/fany_integrations services/branding/src/fany_branding services/notifications/src/fany_notifications services/rules/src/fany_rules
	uv run pytest tests -m "not integration and not load" -q
	REQUIRES_INFRA=1 uv run pytest tests/e2e/test_wirecard_synthetic.py tests/e2e/test_red_flags.py -q
	cd portal && npx vitest run

smoke: ## Hit the smoke service health endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8080/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8080/readyz && echo

graph-smoke: ## Hit the graph service health + IFRS endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8082/healthz && echo
	@echo "GET /schema:";   curl -fsS http://localhost:8082/schema && echo
	@echo "POST /ifrs/normalise:"; curl -fsS -X POST http://localhost:8082/ifrs/normalise -H 'Content-Type: application/json' -d '{"reported_label":"Chiffre d''affaires","jurisdiction":"FR","statement":"pl"}' && echo

agents-smoke: ## Hit the agents harness health endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8085/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8085/readyz && echo


models-smoke: ## Hit the models service health endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8086/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8086/readyz && echo
output-smoke: ## Hit the output service health + pack endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8088/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8088/readyz && echo
	@echo "POST /output/pack:"; curl -fsS -X POST "http://localhost:8088/output/pack?deal_id=01J0DEAL000000000000000001" && echo

	@echo "GET /healthz:"; curl -fsS http://localhost:8087/healthz && echo
	@echo "GET /audit/events:"; curl -fsS "http://localhost:8087/audit/events?limit=1" && echo

dashboard-smoke: ## Hit the dashboard service health endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8090/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8090/readyz && echo
	@echo "GET /dashboard/summary:"; curl -fsS -H "X-Principal-Id: analyst-1" -H "X-Client-Id: client-7" http://localhost:8090/dashboard/summary && echo

admin-smoke: ## Hit the admin service health + admin endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8092/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8092/readyz && echo
	@echo "GET /admin/users:"; curl -fsS -H "X-User-Id: analyst-1" -H "X-User-Role: admin" http://localhost:8092/admin/users && echo

auth-smoke: ## Hit the auth service health + login endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8093/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8093/readyz && echo
	@echo "POST /auth/login:"; curl -fsS -X POST http://localhost:8093/auth/login -H 'Content-Type: application/json' -d '{"email":"admin@fany.example","password":"fany-admin-dev-password"}' && echo

billing-smoke: ## Hit the billing service health + subscription endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8094/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8094/readyz && echo
	@echo "GET /billing/subscription:"; curl -fsS -H "X-User-Id: analyst-1" -H "X-User-Role: analyst" -H "X-User-Org: 01HK153X000000000000000009" http://localhost:8094/billing/subscription && echo


teams-smoke: ## Hit the teams service health + team endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8095/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8095/readyz && echo
	@echo "GET /teams:"; curl -fsS -H "X-User-Id: 01HK153X000000000000000008" -H "X-User-Role: admin" -H "X-User-Org: 01HK153X000000000000000009" http://localhost:8095/teams && echo

integrations-smoke: ## Hit the integrations service health + webhook endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8096/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8096/readyz && echo
	@echo "GET /settings/webhooks:"; curl -fsS -H "X-User-Id: 01HK153X000000000000000008" -H "X-User-Role: admin" -H "X-User-Org: 01HK153X000000000000000009" http://localhost:8096/settings/webhooks && echo

branding-smoke: ## Hit the branding service health + branding endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8097/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8097/readyz && echo
	@echo "GET /settings/branding:"; curl -fsS -H "X-User-Id: 01HK153X000000000000000008" -H "X-User-Role: admin" -H "X-User-Org: 01HK153X000000000000000009" http://localhost:8097/settings/branding && echo

notifications-smoke: ## Hit the notifications service health + inbox endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8098/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8098/readyz && echo
	@echo "GET /notifications/unread-count:"; curl -fsS -H "X-User-Id: analyst-1" -H "X-User-Role: analyst" http://localhost:8098/notifications/unread-count && echo

settings-smoke: ## Hit the settings service health + preferences endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8091/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8091/readyz && echo
	@echo "GET /settings:"; curl -fsS -H "X-User-Id: analyst-1" http://localhost:8091/settings && echo

portal-build: ## Build the portal SPA (Vite)
	cd portal && npm run build

portal-test: ## Run portal Vitest unit tests
	cd portal && npm run test

portal-smoke: ## Hit the portal BFF health + auth endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8089/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8089/readyz && echo
	@echo "GET /bff/health:"; curl -fsS http://localhost:8089/bff/health && echo
	@echo "POST /bff/auth/token:"; curl -fsS -X POST http://localhost:8089/bff/auth/token -H 'Content-Type: application/json' -d '{"user_id":"analyst-1","client_id":"client-7","deal_ids":[]}' && echo
