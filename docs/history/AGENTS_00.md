# AGENTS_00 — Foundation & Infrastructure

> You are the first agent. Everything else depends on you.
> Read `PRD.md` and `PLAN.md` before starting. Respect the ***IMPORTANT*** block in `PRD.md`.

## Goal

Stand up the monorepo, Docker Compose base infra, shared config, the OpenAI-compatible
multi-LLM router, and observability primitives so every later agent can `import` from
shared packages and run against live containers.

## Scope

**In**
- Repo skeleton per `PLAN.md §2.1` (dirs created, `.gitkeep` where needed).
- `infra/docker-compose.yml`: Postgres+pgvectorscale, FalkorDB, MinIO (local encrypted storage stand-in), Redis (deer-flow state + arq job queue), deer-flow harness image, plus a base python `services/*` dev image, arq-scheduler container for cron-scheduled jobs.
- `infra/docker-compose.dev.yml` with hot-reload volume mounts.
- `infra/.env.example` documenting **every** `LLM_*` var and service URL.
- `packages/fany-config`: Pydantic settings, env validation, fail-fast at boot, loads `.env`.
- `packages/fany-llm`: factory `get_client(category)` returning an OpenAI-compatible client. Categories: `fast_extract`, `judgment`, `critical_flag`. Each maps to `LLM_<CATEGORY>_OPENAI_BASE_URL|MODEL|API_KEY`. One `chat_complete(category, messages, **kw)` helper.
- `packages/fany-obs`: structured JSON logger, a `/healthz` + `/readyz` FastAPI helper, OpenTelemetry tracer setup (no-op if endpoint unset).
- `packages/fany-obs/llm_tracker.py`: cost-tracking middleware for LLM spend per category (`fast_extract`, `judgment`, `critical_flag`). Records input/output tokens, cost estimate (configurable rate card), latency. Exposes `GET /metrics/llm` endpoint for Prometheus scrape. Metric: `fany_llm_spend_dollars_total{category}`.
- Base python image with pinned versions: Python 3.12, ruff, mypy, pytest.
- `docs/architecture.md` skeleton with the layout from `PLAN.md §2.1`.
- Root `pyproject.toml` (uv workspace) and a `Makefile` with `make up`, `make down`, `make test`, `make lint`, `make typecheck`.

**Out**
- Any business logic (ingestion, graph, rules, agents). Just the rails.
- Subagent docker containers (PRD: subagents do **not** get dedicated docker).
- Go/Rust services (post-MVP optimization; see PLAN.md §2.0.1).

## Security & secrets management

**Development (v1):**
- `.env` file (never committed; `.env.example` documents structure)
- Local encryption keys for MinIO via `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD` and client-side `DOCUMENT_ENCRYPTION_KEY`
- All secrets via env vars; no hardcoded values

**Production (documented, not implemented in v1):**
- Use AWS Secrets Manager, HashiCorp Vault, or equivalent
- `docs/security.md` (created by this agent) documents:
  - Secret rotation procedure (especially `DOCUMENT_ENCRYPTION_KEY` — requires re-encryption of documents)
  - Key per-client isolation model (future)
  - Minimum rotation cadence recommendations
- Cloud-agnostic: secrets manager abstraction in `packages/fany-config` returns `SecretProvider` protocol

**Key types requiring rotation:**
| Key | Rotation impact | Procedure |
|-----|-----------------|-----------|
| `LLM_*_API_KEY` | Low — just update env | Rotate on provider dashboard, update env, restart services |
| `DOCUMENT_ENCRYPTION_KEY` | High — requires re-encrypt | Generate new key, decrypt old blobs with old key, re-encrypt with new key, atomic switch |
| `MINIO_ROOT_*` | Medium — storage access | Rotate via MinIO console, update env, restart |
| `POSTGRES_*` | Medium — DB access | Rotate via DB admin, update env, restart |

## Dependencies

- None. You are the root.

## Contracts you own and publish

These live in `packages/fany-config` and are imported by all later agents:

1. **Settings** (`fany_config.Settings`): all env validated; `LLM_FAST_EXTRACT_*`, `LLM_JUDGMENT_*`, `LLM_CRITICAL_FLAG_*`, plus `POSTGRES_DSN`, `FALKORDB_URL`, `MINIO_ENDPOINT`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `DOCUMENT_ENCRYPTION_KEY`, `REDIS_URL`, `ARQ_SCHEDULER_ENABLED` (default true), `LLM_COST_TRACKING_ENABLED` (default true), `LLM_RATE_CARD_*` (optional overrides per category).
2. **`get_client(category: str)`** and **`chat_complete(...)`** in `packages/fany-llm`.
3. **Health/ready helpers** in `packages/fany-obs`: `build_health_app(service_name, ready_fn)`.
4. **LLM cost tracker** in `packages/fany-obs`: `LLMCostTracker` writes to `llm_spend_log` table; `get_spend_by_category()`; Prometheus export.
5. **Presidio contract fixture** in `packages/fany-config/presidio_fixture.py`: mock `POST /anonymise` response for unit tests. Used by AGENTS_01 and AGENTS_03 when `PRESIDIO_ENABLED=false`.

## Implementation notes

- Use **uv** workspaces; shared packages declared in root `pyproject.toml`.
- deer-flow: clone/pin the harness per https://github.com/bytedance/deer-flow — vendor its python entrypoint, do not write a competing orchestrator.
- pgvectorscale: use the official `tembo` image or the pgvector + timescale combination; ensure `CREATE EXTENSION` runs on init.
- FalkorDB: official image, expose `7379`.
- Everything cloud-agnostic: no AWS-specific SDKs in shared packages; storage abstraction in `packages/fany-config` returns a `Storage` protocol implemented by an S3-compatible client (MinIO locally).
- **Inter-service trust model (v1)**: all services share a single Docker Compose network (`fany.internal`). No per-request auth or mTLS between services at this stage. When migrating to cloud, add network policies / mTLS without changing business logic.

## Success criteria

- `cp infra/.env.example .env` (with dummy LLM keys) then `docker compose -f infra/docker-compose.yml up -d` exits 0 and all containers become healthy.
- `make lint` (ruff) and `make typecheck` (mypy --strict on `packages/`) pass on a clean repo.
- `make test` runs and passes (even if only smoke tests exist).
- `packages/fany-llm.chat_complete("fast_extract", [{"role":"user","content":"ping"}])` returns a string when pointed at any OpenAI-compatible endpoint (verified with a mock server in tests).
- Postgres has `vector` and `vectorscale` extensions installed; FalkorDB responds to `PING`.
- A smoke service exposing `/healthz` and `/readyz` returns 200.

## Tests

- `tests/fany_config/test_settings.py`: missing required env → raises; valid env → loads.
- `tests/fany_llm/test_router.py`: `get_client` returns client whose base_url matches the category env; unknown category raises `ValueError`.
- `tests/fany_llm/test_chat_complete.py`: uses `respx`/`httpx` mock OpenAI endpoint; asserts request hits the configured `LLM_<CATEGORY>_OPENAI_BASE_URL` and sends `Authorization: Bearer <key>`.
- `tests/infra/test_compose_health.py` (integration, gated by `REQUIRES_INFRA=1`): after `up`, hits each service's `/healthz`.
- `tests/fany_obs/test_health.py`: `build_health_app` returns a FastAPI app; `/healthz` 200; `/readyz` reflects a fake ready fn.
- `tests/fany_obs/test_llm_tracker.py`: `LLMCostTracker.record(category="fast_extract", input_tokens=100, output_tokens=50)` persists to db; `get_spend_by_category()` returns correct sum; Prometheus metric appears at `/metrics/llm`.
- `tests/fany_config/test_presidio_fixture.py`: fixture returns expected mock response; PII redaction pattern matches fixture config.
- `tests/infra/test_arq_scheduler.py` (integration, gated by `REQUIRES_INFRA=1`): scheduler container healthy; arq job queue accepts scheduled task; cron config parses correctly.
- `tests/fany_config/test_secrets_providers.py`: `SecretProvider` protocol; mock Vault/AWS Secrets Manager implementations work; env fallback works in dev.

**Load/performance test placeholders (AGENTS_01 integration)**
- `tests/infra/test_load_ingestion.py` (gated by `REQUIRES_LOAD_TEST=1`): uploads a 50-page fixture PDF and asserts extraction completes within 60s with reasonable memory/CPU bounds. Run via `make load-test` (separate from unit/integration suite). Document baseline thresholds in `docs/performance.md`.

## Definition of done

All success criteria green, `docs/architecture.md` lists this agent's slice, `.env.example` has zero undocumented vars, and the next agent can `from fany_llm import get_client` without writing infra.
