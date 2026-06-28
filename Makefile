.PHONY: help up down logs ps build test lint typecheck format install e2e load-test smoke graph-smoke agents-smoke models-smoke audit-smoke output-smoke portal-smoke portal-build portal-test

COMPOSE ?= docker compose
COMPOSE_FILE ?= infra/docker-compose.yml
DEV_FILE ?= infra/docker-compose.dev.yml
PY ?= python

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install uv workspace + dev deps
	uv sync

up: ## Start base infra containers (detached)
	$(COMPOSE) -f $(COMPOSE_FILE) up -d

up-dev: ## Start infra with dev hot-reload overrides
	$(COMPOSE) -f $(COMPOSE_FILE) -f $(DEV_FILE) up -d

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
	uv run mypy --strict --config-file=pyproject.toml services/rules/src/fany_rules

test: ## Run unit tests (skips infra/load-gated tests)
	uv run pytest tests -m "not integration and not load"

test-integration: ## Run infra-gated integration tests
	REQUIRES_INFRA=1 uv run pytest tests -m integration

load-test: ## Run load/perf tests (separate from CI)
	REQUIRES_LOAD_TEST=1 uv run pytest tests -m load

e2e: ## Run end-to-end Wirecard suite (M9 gate)
	REQUIRES_INFRA=1 uv run pytest tests/e2e -v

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

portal-build: ## Build the portal SPA (Vite)
	cd portal && npm run build

portal-test: ## Run portal Vitest unit tests
	cd portal && npm run test

portal-smoke: ## Hit the portal BFF health + auth endpoints
	@echo "GET /healthz:"; curl -fsS http://localhost:8089/healthz && echo
	@echo "GET /readyz:";  curl -fsS http://localhost:8089/readyz && echo
	@echo "GET /bff/health:"; curl -fsS http://localhost:8089/bff/health && echo
	@echo "POST /bff/auth/token:"; curl -fsS -X POST http://localhost:8089/bff/auth/token -H 'Content-Type: application/json' -d '{"user_id":"analyst-1","client_id":"client-7","deal_ids":[]}' && echo
