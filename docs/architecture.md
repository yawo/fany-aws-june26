# Fany — Architecture

> Living document. Each agent appends to only the slices it owns (PRD cross-cutting mandate).

## 1. Overview

Fany is a rules-based adjusted-financials engine for European mid-market PE.
Reported financials go in; auditable, investment-grade analysis comes out in
24–72h instead of 3–6 weeks.

Five-layer architecture (PRD §"Build vs partner"):

| Layer | PRD decision | Category | Owner |
| :-- | :-- | :-- | :-- |
| L1 Ingestion & document management | License & integrate (Docling, encrypted storage, React portal, deer-flow harness, GraphRAG, multi-LLM config) | 3 | AGENTS_01 |
| L2 Extraction & knowledge graph | Build & own — financial entity schema (FalkorDB), IFRS normalisation mapping, cross-document linker (LangGraph) | 1 | AGENTS_02, AGENTS_03 |
| L3 Accounting analysis agents | Build & own — deer-flow harness + LangGraph; 5 specialist agents; LLM routing | 1 | AGENTS_05, AGENTS_06 |
| L4 Rules engine | Build & own — CFI base rules, SEC/ESMA, practitioner feedback loop, possible DSL | 1 | AGENTS_04 |
| L5 Financial models | Build thin on licensed data — DCF, LBO, Damodaran inputs | 2 | AGENTS_07 |

## 2. Monorepo layout (PLAN §2.1)

```
fany/
  infra/
    docker-compose.yml          # base infra: postgres+pgvectorscale, falkordb, minio, redis, arq-scheduler, deer-flow, smoke
    docker-compose.dev.yml      # hot-reload overrides
    Dockerfile                  # base python dev/service image
    Dockerfile.smoke            # smoke service (health endpoints)
    .env.example                # all LLM_* and service config
    init/                       # db init, seeders (extensions.sql)
  packages/
    fany-config/                # shared config loader + env validation (python)
    fany-llm/                  # OpenAI-compatible multi-LLM client factory + router (python)
    fany-obs/                  # logging, metrics, tracing, LLM cost tracker (python)
  services/
    ingestion/                 # L1 — Docling OCR, encryption, upload API, registry (AGENTS_01)
    graph/                     # L2 — FalkorDB schema, IFRS mapping, cross-doc linker (AGENTS_02, AGENTS_03)
    rules/                     # L4 — rules engine, CFI base, SEC/ESMA ingestion, DSL (AGENTS_04)
    agents/                    # L3 — deer-flow harness, LangGraph router, specialist agents (AGENTS_05, AGENTS_06)
    models/                    # L5 — DCF, LBO, Damodaran loader, Excel export (AGENTS_07)
    audit/                     # audit trail + feedback pipeline + Presidio anonymisation (AGENTS_08)
    output/                    # one-page, analysis pack PDF, EBITDA bridge (AGENTS_09)
    portal/                     # React + TypeScript client portal + BFF (AGENTS_10)
  data/
    rules/                     # CFI rules, parsed SEC comment letters, ESMA
    datasets/                  # Wirecard 2016-2018, Damodaran, fixtures
  tests/
    e2e/                        # cross-service E2E (Wirecard run, AGENTS_11)
  docs/
    architecture.md            # this file
    security.md                # secret rotation procedure
    compliance/                # EU AI Act evidence pack (AGENTS_11)
    demo/                      # Wirecard demo script (AGENTS_11)
```

## 3. AGENTS_00 slice — Foundation & Infrastructure

Owner: AGENTS_00. Scope: the rails every later agent builds on.

### 3.1 Containers (infra/docker-compose.yml)

| Service | Image | Purpose | Port |
| :-- | :-- | :-- | :-- |
| postgres | timescale/timescaledb-ha:pg16 | Relational store + `vector` + `vectorscale` extensions | 5432 |
| falkordb | falkordb/falkordb:latest | Graph store (redis-protocol) | 7379 |
| minio | quay.io/minio/minio:latest | S3-compatible encrypted storage stand-in | 9000/9001 |
| redis | redis:7-alpine | deer-flow state + arq job queue | 6379 |
| arq-scheduler | python:3.12-slim | Cron-scheduled jobs against the arq queue | 8000 (health) |
| deer-flow | python:3.12-slim | Standing runtime for the deer-flow harness (AGENTS_05 fills in) | — |
| smoke | built from infra/Dockerfile.smoke | `/healthz` + `/readyz` FastAPI app via fany_obs | 8080 |

All services share the `fany.internal` bridge network. v1 has no per-request
auth between services (PRD inter-service trust model); cloud migrations add
mTLS / network policies without changing business logic.

### 3.2 Shared packages

- `fany-config` — `Settings` (pydantic-settings), `get_settings()`, ULID helpers,
  `SecretProvider` protocol + `EnvSecretProvider`, Presidio mock fixture.
- `fany-llm` — `get_client(category)`, `chat_complete(category, messages, **kw)`.
  Categories: `fast_extract`, `judgment`, `critical_flag`.
- `fany-obs` — `build_health_app(service_name, ready_fn)`, `structured_logger`,
  `get_tracer()` (no-op when OTEL endpoint unset), `LLMCostTracker`.

### 3.3 Shared contracts (PLAN §2.2)

- Canonical id: every entity/document/adjustment/flag/rule has a ULID string
  (`fany_config.new_id()`).
- Audit trail envelope (owned by AGENTS_08): `{ulid, ts, actor, action,
  input_ref, output_ref, rule_version, confidence, source_refs[]}`.
- Adjusted-financials contract (owned by AGENTS_05): `{reported, adjustments[],
  adjusted, flags[], confidence, rule_versions[]}`.
- Every LLM call goes through `fany-llm`; no direct OpenAI client instantiation.

### 3.4 Success criteria (M1 gate)

- `cp infra/.env.example .env` then `docker compose -f infra/docker-compose.yml up -d` exits 0 and all containers become healthy.
- `make lint` (ruff) and `make typecheck` (mypy --strict on packages/) pass on a clean repo.
- `make test` runs and passes (smoke tests at minimum).
- `packages/fany-llm.chat_complete("fast_extract", ...)` returns a string against any OpenAI-compatible endpoint (verified with a mock server in tests).
- Postgres has `vector` and `vectorscale` extensions installed; FalkorDB responds to `PING`.
- A smoke service exposing `/healthz` and `/readyz` returns 200.

## 4. AGENTS_02 slice — Graph Schema & IFRS Normalisation (Layer 2)

Owner: AGENTS_02. Scope: the proprietary financial-entity graph schema in
FalkorDB and the IFRS normalisation mapping service. This schema is a stated
moat (PRD Session 3) and evolves safely with versioning.

### 4.1 Service layout (`services/graph/src/fany_graph/`)

| Module | Purpose |
| :-- | :-- |
| `schema/types.py` | Node labels, edge types, `NodeProps`/`EdgeProps`, strict validators. |
| `schema/constants.py` | Single source of truth for `SCHEMA_VERSION`. |
| `schema/migrations.py` | Additive migration history; `is_compatible`, `node_labels_at`. |
| `store/base.py` | `GraphStore` protocol + `InMemoryGraphStore` + `FalkorDBGraphStore` (lazy). |
| `ifrs/normaliser.py` | IFRS normalisation: deterministic → fuzzy → LLM (`fast_extract`) fallback. |
| `registry.py` | Write/read workflows + IFRS delegation behind the HTTP API. |
| `api/app.py` | FastAPI: `/ifrs/normalise`, `/graph/entities`, `/graph/query`, `/schema`. |

### 4.2 Schema (additive only)

- Node labels: `Company`, `ReportingPeriod`, `Statement`, `LineItem`, `Footnote`,
  `Disclosure`, `ManagementStatement`, `Adjustment`, `Flag`, `SourceDocument`,
  `ExternalSignal`.
- Statement kinds: `bs`, `pl`, `cf`, `notes`, `md&a`, `external_signal`.
- Edge types: `REPORTS`, `CONTAINS`, `QUALIFIES`, `CONTRADICTS`, `EXPLAINS`,
  `ADJUSTED_TO`, `SOURCED_FROM`, `REFERS_TO`.
- Every node carries `schema_version`; migrations never drop or rename an
  existing label/type/prop (the versioning invariant, asserted in
  `tests/graph/test_versioning.py`).

### 4.3 IFRS normalisation

- Canonical taxonomy: `data/ifrs/canonical_taxonomy.json` (~90 names seeded
  from IAS 1 + IFRS 15/16; extend as Wirecard data demands).
- Deterministic mappings: `data/ifrs/mappings.json` + `data/ifrs/mappings.csv`
  (append-only; FR/DE/EN/IT/ES/NL).
- Resolution order: deterministic (exact, case + diacritic folded, conf 1.0)
  → fuzzy (`difflib` token-sort ratio) → LLM fallback via `fany_llm`
  (`fast_extract`).
- Confidence < 0.7 → `status="pending_review", canonical_ifrs=null` for the
  AGENTS_08 feedback loop.

### 4.4 Contracts published

- `graph.write` (`POST /graph/entities`) — consumed by AGENTS_03. Strict schema
  validation (422); idempotent on ULID (200, `created=false`); conflicting
  label on an existing ULID → 409.
- `graph.read` (`GET /graph/query?deal_id=&node_type=&depth=&limit=&offset=`)
  — consumed by the AGENTS_10 BFF for the knowledge-graph explorer. Depth
  capped at 5, page size at 500; never exposes DB credentials.
- `ifrs.normalise` response schema — `data/ifrs/canonical_taxonomy.json` is the
  source of truth.
- OpenAPI: `docs/api/graph_openapi.yaml`.

### 4.5 Infra

- `infra/init/falkor_schema.cypher` — idempotent Cypher init (constraints +
  indexes; safe to re-run).
- `infra/Dockerfile.graph` — service image; installs the FalkorDB client
  lazily (its `redis>=7.1` pin is incompatible with the workspace's arq pin,
  so it is installed only in this container, not via the workspace).
- `infra/docker-compose.yml` `graph` service (port 8082), with dev
  hot-reload override in `infra/docker-compose.dev.yml`.

### 4.6 Success criteria (M2 gate)

- FalkorDB schema created on `docker compose up`; `MATCH (n) RETURN count(n)`
  works (via `infra/init/falkor_schema.cypher`).
- Writing a `Company → ReportingPeriod → Statement → LineItem` chain succeeds;
  reading it back returns the same structure (`tests/graph/test_schema.py`).
- `ifrs/normalise` maps `"Chiffre d'affaires"` (FR) and `"Umsatzerlöse"` (DE)
  to `Revenue` with confidence ≥0.8 (`tests/graph/test_ifrs_map.py`).
- Unknown reported label returns `canonical=null, confidence<0.7,
  status=pending_review` (`tests/graph/test_ifrs_map.py`).
- Re-running the seed is idempotent (`tests/graph/test_versioning.py`).
- `GET /graph/query?deal_id=X` returns nodes + edges; pagination works; depth
  limit enforced; no DB credentials in response (`tests/graph/test_read_api.py`).
- `make lint`, `make typecheck` (graph), and `make test` are green.


## 5. Extraction & Cross-Document Linker (AGENTS_03, Layer 2)

> Mounted on the `graph` service (same process, same FalkorDB). Consumes Docling
> JSON from AGENTS_01 and the graph write API + IFRS service from AGENTS_02.

### 5.1 Service layout (`services/graph/src/fany_graph/`)

- `extraction/` — extractors:
  - `statement.py` — balance sheet / P&L / cash-flow tables → `LineItem` nodes
    (label/value pairs, IFRS-normalised via AGENTS_02, page refs preserved).
  - `footnote.py` — footnote + disclosure extractors; maps them to the line
    items they reference (diacritic-folded mention match).
  - `management.py` — MD&A sentences referencing financial figures.
  - `external.py` — news/press item → `external_signal` node.
  - `models.py` — `ExtractedLineItem` / `Footnote` / `Disclosure` /
    `ManagementStatement` / `ExternalSignal` + `Provenance`.
- `linker/` — LangGraph cross-document linker:
  - `graph.py` — `LinkerGraph` with nodes `extract_candidates` → `embed` →
    `retrieve_candidates` → `classify_relation` → `write_edges`.
  - `embeddings.py` — BGE3 local path (sentence-transformers, degrades to a
    deterministic hash embedder when the model is unavailable) + Cohere
    embed-v3 via OpenAI-compatible API (`USE_COHERE_EMBED=1`).
  - `judgment.py` — keyword-first verdict + `fany_llm.judgment` fallback;
    Presidio anonymisation gate before any external LLM call
    (`REQUIRES_AGENTS_08=1`).
  - `state.py` — `LinkerState` (TypedDict) persisted per deal.
- `run.py` — `ExtractionPipeline` + `RunTracker` + checkpointer factory
  (`_build_checkpointer`: Redis when RedisJSON present, sqlite fallback).
- `ids.py` — `deterministic_id(source, page, label, canonical_ifrs)` for
  idempotent extracted-node ULIDs.

### 5.2 Contracts published

- `POST /extraction/run?deal_id=...[&run_id=...]` → `{deal_id, run_id, status}`;
  `GET /extraction/runs/{run_id}` → progress + counts.
- `GET /extraction/relations` → `["QUALIFIES","CONTRADICTS","EXPLAINS"]`.
- Linker edge metadata: `{relation, confidence, evidence:[{document_ulid,
  page, quote}]}` (verbatim quote spans for the AGENTS_08 audit trail).
- OpenAPI: `docs/api/graph_openapi.yaml` (extraction paths + schemas).

### 5.3 Provenance + idempotency

- Every extracted node (`LineItem`, `Footnote`, `Disclosure`,
  `ManagementStatement`, `ExternalSignal`) carries `source_document_ulid`,
  `page`, `bbox`, `extractor_version`.
- Extracted-node ULIDs are derived from `(source_ulid, page, label,
  canonical_ifrs)` so a resumed run re-writes the same node (idempotent on
  `(source_ulid, page, label)`).
- `write_edge` MERGEs on `(from, to, type)` so re-linking is a no-op.
- Each extracted node is anchored to its `SourceDocument` via `SOURCED_FROM`.

### 5.4 Checkpointing + resumability

- LangGraph checkpointer: Redis (deer-flow harness state) when the RedisJSON
  module is present; sqlite on disk under `FANY_CHECKPOINT_DIR` otherwise
  (dev/CI). The linker probes Redis with a `JSON.SET` before adopting it so a
  plain `redis:7-alpine` (no RedisJSON) cleanly falls back to sqlite.
- A killed run resumed with `?run_id=` restores state from the last checkpoint
  and writes no duplicate nodes/edges (`tests/extraction/test_resumability.py`,
  `tests/extraction/test_chaos_resumability.py` gated by `REQUIRES_CHAOS=1`).

### 5.5 Success criteria (M3 gate)

- Running extraction on a fixture annual report produces ≥1 `LineItem` per
  major statement section, each with IFRS canonical name + page ref
  (`tests/extraction/test_statement_parser.py`).
- Footnote qualifying a revenue number → `QUALIFIES` edge with confidence +
  verbatim quote (`tests/extraction/test_footnote_link.py`).
- News contradicting a reported figure → `CONTRADICTS` edge
  (`tests/extraction/test_contradiction.py`).
- Every written node has non-null `source_document_ulid` and `page`
  (`tests/extraction/test_provenance.py`).
- BGE3 path returns vectors of expected dim; Cohere path used when
  `USE_COHERE_EMBED=1` (`tests/extraction/test_embeddings.py`).
- Presidio anonymises PII before an external LLM call when policy requires it
  (`tests/extraction/test_presidio_before_llm.py`, gated by
  `REQUIRES_AGENTS_08=1`).
- `make lint`, `make typecheck` (graph), and `make test` are green.


## AGENTS_05 slice — Agent Harness & Router

Owner: AGENTS_05. Scope: deer-flow in-process orchestration + LangGraph router
+ resumable Run abstraction + confidence aggregation + the
`AdjustedFinancials` finalise node.

### Components

- **deer-flow harness** (`services/agents/src/fany_agents/harness/deerflow.py`):
  in-process orchestration driver. Subagents run as python objects within the
  harness process (PRD: "Subagents do NOT have dedicated docker"). deer-flow's
  standing image is provided by AGENTS_00; the orchestration loop contract is
  vendored here.
- **LangGraph router** (`services/agents/src/fany_agents/router/graph.py`):
  graph nodes `plan` → `dispatch` → `collect` → `aggregate_confidence` →
  `finalise`. `plan` decides which specialists are needed per statement/entity;
  `dispatch` fans out in-process; `finalise` aggregates every `AgentResult`
  into the canonical `AdjustedFinancials`.
- **Run abstraction** (`harness/state.py`): `POST /agents/run?deal_id=...`
  starts a run; `GET /agents/runs/{id}` returns state. Per-deal, persisted,
  resumable via the LangGraph checkpointer (Redis in production, sqlite in
  dev/CI). A resumed run does not re-dispatch specialists that already
  produced an `AgentResult`, so no duplicate adjustments/flags.
- **Confidence aggregation** (`confidence.py` + `docs/confidence_model.md`):
  weighted combination of per-agent confidence + rule confidence (AGENTS_04) +
  data-quality signals. Per-component weights recorded on the audit trail (EU
  AI Act explainability). A failed specialist contributes `0.0` with full
  weight kept (a failure must never inflate the survivors' share).
- **Adjusted-financials contract** (`packages/fany-config/adjusted_financials.py`):
  `{reported, adjustments[], adjusted, flags[], confidence, rule_versions[]}`.
  Published in `fany-config` so AGENTS_07/09 import it without depending on
  the agents service. Specialists produce intermediate `AgentResult` objects;
  they do NOT produce `AdjustedFinancials` directly.
- **SpecialistAgent protocol** (`protocol.py`): input = graph slice + rule
  outputs; output = `{adjustments[], flags[], confidence, rationale}`. AGENTS_06
  implements this protocol.

### Contracts published

- `SpecialistAgent` protocol + `AgentResult` dataclasses (AGENTS_06 implements).
- `AdjustedFinancials` in `packages/fany-config` (AGENTS_07/09 import).
- `POST /agents/run` + `GET /agents/runs/{id}` OpenAPI
  (`docs/api/agents_openapi.yaml`).
- Audit event envelope emitted on every state transition (AGENTS_08 consumes).

### Out of scope

- Specialist agent implementations (AGENTS_06).
- Audit trail writing internals (AGENTS_08) — the harness emits audit events
  to a bus AGENTS_08 consumes.

### Design — deer-flow mandate + ADR-0001 deviation

PRD/PLAN mandate that deer-flow (`https://github.com/bytedance/deer-flow`) be
the agent layer, and AGENTS_00 explicitly says: *"vendor its python entrypoint,
do not write a competing orchestrator."* This slice records a deliberate,
signed-off deviation from that letter, documented as ADR-0001 (see
`docs/adr/0001-deer-flow-in-process-shim.md`) and summarised here.

**Decision.** Vendor the *contract* of deer-flow's orchestration loop
(`plan → dispatch → collect → aggregate_confidence → finalise`) as the thin
in-process `DeerFlowHarness` driver in
`services/agents/src/fany_agents/harness/deerflow.py`, rather than vendoring
the bytedance/deer-flow python package and routing runs through it.

**Rationale.** The bytedance/deer-flow repository is a research demo with a
different state model + a CLI/streamlit entrypoint designed for human-in-the-loop
report generation, not an embeddable multi-specialist financial pipeline. Its
public loop contract (the four-stage plan/dispatch/collect/finalise flow with a
persisted state backend) is what Fany actually needs; vendoring the package
verbatim would pull in an incompatible state model, a streamlit UI dependency,
and a different graph dialect than the LangGraph router Fany uses. The
in-process shim is the contract surface: it preserves the loop shape, keeps
subagents as in-process python objects (PRD: "Subagents do NOT have dedicated
docker"), and wires the state backend to a LangGraph checkpointer
(Redis in production, sqlite in dev/CI).

**Consequences.**

- The deer-flow compose container (`infra/docker-compose.yml`, image
  `python:3.12-slim`, `command: ["sleep", "infinity"]`) is a standing image
  placeholder only; it is NOT the deer-flow runtime. It exists so the harness
  has its runtime image available if a future migration vendors the real
  package (ADR-0001 records the migration path).
- The contract surface is `DeerFlowHarness` + the LangGraph router; the loop
  is the same four-stage flow, implemented in-process.
- The M9 E2E gate (`make e2e` / `tests/e2e/test_wirecard.py`) passes against
  the in-process shim, which is the proof that the contract is honoured.
- Re-evaluate when bytedance/deer-flow publishes an embeddable python package
  with a compatible state model; the shim is the documented migration point.

## AGENTS_06 slice — Specialist Accounting Agents (Layer 3)

Owner: AGENTS_06. Scope: the five PRD-mandated specialist accounting agents that
run inside the AGENTS_05 harness.

### Components

- **`services/agents/src/fany_agents/specialists/`**:
  - `base.py` — shared `BaseSpecialist` + graph-slice helpers (line items,
    relations, verbatim quotes) + the seeded-LLM judgment helper that records a
    prompt+response hash on every `AgentResult` for reproducibility.
  - `revenue.py` — `RevenueRecognitionSpecialist` (booking policies, milestone
    billing, channel stuffing, related-party revenues).
  - `expense.py` — `ExpenseNormalisationSpecialist` (one-offs, D&A, IFRS 16
    leases, R&D capitalisation vs expensing).
  - `working_capital.py` — `WorkingCapitalSpecialist` (DSO/DIO/DPO, factoring,
    covenant manipulation).
  - `balance_sheet.py` — `BalanceSheetQualitySpecialist` (goodwill impairment,
    asset valuation, off-balance-sheet exposures).
  - `management.py` — `ManagementIntegritySpecialist` (narrative vs numbers,
    auditor change, related-party flags).
  - `__init__.py` — `default_registry()` factory that registers all five
    specialists (the agents API boots with them registered).

### Contracts published

- Each agent's `AgentResult` conforming to the AGENTS_05 protocol
  (`{agent_name, adjustments[], flags[], confidence, rationale}`).
- Per-agent detection catalogues in `docs/agents/<name>.md`.
- `docs/agents/confidence_levels.md` — confidence calculation per agent +
  nondeterminism tolerance (EU AI Act evidence artifact).

### Design

- Specialists **aggregate** rule outputs (AGENTS_04) in their domain, enriching
  each with verbatim quotes + IFRS refs; they do **not** redefine rules.
- Specialists **add specialist-only judgment** the rules cannot express
  (revenue-vs-cashflow divergence, IFRS 16 lease mismatch, goodwill-to-equity,
  narrative-vs-numbers, etc.).
- Every flag carries `recommended_verification` (PRD red-flags report +
  EU AI Act Art. 14 human oversight).
- LLM routing follows the PRD strategy: `judgment` for anomaly reasoning,
  `critical_flag` only for the highest-stakes flags; every LLM call records a
  prompt+response hash for reproducibility.

## AGENTS_07 slice — Financial Models (Layer 5)

Owner: AGENTS_07. Scope: DCF + LBO models populated automatically from AGENTS_06
adjusted financials, with documented assumptions, three scenarios, Excel export,
and Damodaran market-data inputs (PRD: "do not build the DCF before the adjusted
financials engine works").

### Components

- **`services/models/src/fany_models/dcf.py`** — `DCFModel`: free cash-flow
  projection from adjusted financials, WACC from a Damodaran snapshot, Gordon
  terminal value, and a sensitivity grid on growth/discount. Kept lean (~200
  lines of core logic per PRD). Publishes `DCFResult {equity_value,
  enterprise_value, wacc, components, scenarios[], assumptions[], sensitivity}`.
- **`services/models/src/fany_models/lbo.py`** — `LBOModel`: sources & uses,
  debt schedule (interest + mandatory amort + cash sweep), IRR at proposed
  entry price, three scenarios driven by the exit multiple. Publishes
  `LBOResult {irr, moic, scenarios[], debt_schedule, assumptions[]}`. Debt
  schedule balances (sources=uses).
- **`services/models/src/fany_models/damodaran_loader.py`** — `DamodaranLoader`:
  ingests Damodaran public datasets (risk-free rate, ERP, sector betas) into a
  versioned local cache (`data/datasets/damodaran/vYYYYMMDD/`) with a per-file
  SHA-256 `manifest.json`. `load_snapshot` is hermetic (never hits the network;
  seeds a fixture snapshot when none exists); `refresh` re-fetches + detects
  changes via checksum. Publishes `WaccComponents` traceable to a snapshot version.
- **`services/models/src/fany_models/damodaran_refresh.py`** — arq-scheduler
  job (`DAMODARAN_REFRESH_CRON`, default `0 0 1 * *` monthly) that re-fetches
  Damodaran datasets, creates versioned snapshots on checksum change, retries
  on transient failure, and writes a `damodaran.refresh` audit event. Uses the
  arq-scheduler container from AGENTS_00.
- **`services/models/src/fany_models/excel_export.py`** — `export_dcf` /
  `export_lbo` / `export_combined`: produces `.xlsx` with four sheets
  (Assumptions, DCF, LBO, Scenarios). Formulas live where a VP expects them
  (so they can extend); the Assumptions sheet cites the Damodaran snapshot.
- **`services/models/src/fany_models/assumptions.py`** — `AssumptionsLog` +
  `Scenario` + audit bus: every assumption (growth, WACC components, exit
  multiple) recorded with rationale + source; emitted to the audit trail via
  `emit_assumptions` (AGENTS_08 consumes). Each scenario names its single
  driving assumption + a one-paragraph narrative (PRD Layer 2 §Financial model).
- **`services/models/src/fany_models/runners.py`** — `ModelsRunner`: fetches
  `AdjustedFinancials` for a deal from AGENTS_05 (`AGENTS_BASE_URL`) and drives
  both models; tests inject a stub loader so runs stay hermetic.
- **`services/models/src/fany_models/api/app.py`** — FastAPI app exposing
  `POST /models/dcf?deal_id=...`, `POST /models/lbo?deal_id=...`,
  `GET /models/{run_id}/excel`, and `POST /models/damodaran/refresh`.

### Contracts published

- `DCFResult {equity_value, enterprise_value, wacc, components, scenarios[],
  assumptions[], sensitivity[], snapshot_version}`.
- `LBOResult {irr, moic, scenarios[], debt_schedule, assumptions[], sources_uses}`.
- Excel export schema (sheets: Assumptions, DCF, LBO, Scenarios).
- `WaccComponents {risk_free_rate, equity_risk_premium, beta, snapshot_version}`.

### Out of scope

- Market-data licensing (Bloomberg/Refinitiv) — year two.
- Model UI/sensitivity simulator (AGENTS_10 portal embeds results; AGENTS_09
  renders in the analysis pack).
- arq scheduler infra (owned by AGENTS_00; this agent registers the cron job).

### Design

- DCF/LBO inputs are populated automatically from AGENTS_06 adjusted financials;
  no manual entry (PRD: "the differentiation is automatic population from
  adjusted financials with documented assumptions").
- Damodaran inputs are versioned; every WACC assumption cites the snapshot
  version it used (EU AI Act record-keeping; reproducibility).
- No false precision: every assumption is labelled derived vs reported
  (`Assumption.derived`).
- Three scenarios only (base/upside/downside); each perturbs a single driving
  assumption (DCF: revenue growth; LBO: exit multiple) and carries a
  one-paragraph narrative naming that assumption.

## 10. AGENTS_10 slice — Client Portal + BFF

Owner: AGENTS_10. Scope: a React + TypeScript (Vite) client portal under
`portal/` and a thin auth-aware BFF under `services/portal/` (workspace member
`fany-portal`).

### 10.1 BFF

| Endpoint group | Upstream | Purpose |
| :-- | :-- | :-- |
| `/bff/auth/token`, `/bff/auth/whoami` | — | Issue + verify signed bearer tokens |
| `/bff/documents` (POST/GET), `/bff/documents/{id}` | AGENTS_01 | Upload + list + view documents |
| `/bff/documents/{deal_id}/checklist[/{kind}]`, `/bff/documents/{deal_id}/coverage` | AGENTS_01 | Data-room checklist UI + coverage map |
| `/bff/graph` | AGENTS_02 | Knowledge-graph explorer (server-side query; no DB creds) |
| `/bff/agents/run`, `/bff/agents/runs[/{id}]` | AGENTS_05 | Deal run status (polled) |
| `/bff/models/{dcf,lbo}`, `/bff/models/{run_id}/excel` | AGENTS_07 | Sensitivity recompute + Excel download |
| `/bff/output/{deal_id}/simulator`, `/bff/output/pack`, `/bff/output/{deal_id}/{kind}.pdf` | AGENTS_09 | Simulator spec + one-page + analysis pack PDFs |
| `/bff/flags` | AGENTS_08 | Ranked red flags |
| `/bff/feedback` | AGENTS_08 | Confirm/reject/modify feedback into the rules loop |
| `/bff/audit/events`, `/bff/audit/trace/{entity_ulid}`, `/bff/audit/export` | AGENTS_08 | Audit trail browser + provenance + export |

Auth (v1): signed HMAC bearer tokens (`docs/portal_auth.md`). 401 without a
token; 403 cross-deal. OIDC is the documented production upgrade path.

### 10.2 SPA

React 19 + TypeScript + Vite. No heavyweight UI framework (plain CSS + accessible,
WCAG-AA-minded components). Tabs: Workspace, Checklist, Graph, Simulator, Red
flags, Audit. Run status polled (`usePolling`); simulator debounced
(`useDebouncedValue`, 400 ms). Bundle ~220 kB / ~69 kB gzip.

### 10.3 Containers

| Service | Image | Port |
| :-- | :-- | :-- |
| portal (BFF) | built from `infra/Dockerfile.portal` | 8089 |
| portal-spa (static) | built from `infra/Dockerfile.portal-spa` | 80 |

The BFF serves the built SPA from `FANY_PORTAL_DIST` via `StaticFiles(html=True)`
mounted at `/` (so `/assets/*` + nested client-side routes resolve on the same
origin as `/bff/*` — cookies/CORS-free, matching the Vite dev proxy). When no
dist is configured it returns a JSON "BFF is up" placeholder at `/`.

## AGENTS_01 slice — Ingestion & Document Management (Layer 1)

Owner: AGENTS_01. Scope: a `services/ingestion` FastAPI service that accepts
PDF/Excel/image uploads, runs Docling extraction, encrypts the original +
extracted payload, registers the document in a postgres registry, and emits a
normalised extraction payload for AGENTS_02 (graph) and AGENTS_03 (linker).
PRD decision: License & integrate (Category 3) — Docling for extraction/OCR,
encrypted local storage, manual upload in year one.

### Components

- **Upload API** (`services/ingestion/src/fany_ingestion/app.py`):
  `POST /documents` (multipart) → upload + classify type
  (`annual_report`, `interim`, `management_letter`, `news`, `other`) via a thin
  rule-based classifier with an LLM fallback through `fany_llm`;
  `GET /documents/{id}` → metadata + signed URL to decrypted blob;
  `GET /documents/{id}/extraction` → Docling JSON payload;
  `POST /documents/{id}/anonymise` → calls the Presidio service owned by
  AGENTS_08.
- **Document registry** (`registry.py`): postgres-backed registry of
  `{ulid, deal_id, kind, storage_key, extraction_payload_url}`; idempotent on
  content hash so re-uploading the same file returns the same `document_ulid`.
- **Extractor** (`extractor.py`): Docling OCR + layout analysis, chunked via
  `arq` (redis worker) so large files do not block the request; classification
  confidence `< 0.6` marks `kind=other` and logs.
- **Crypto + storage** (`crypto.py`): AES envelope encryption of original +
  extracted payload before they land in MinIO; signed URLs decrypt on download.
- **Event publisher** (`events.py`): emits
  `{event:"document.ingested", document_ulid, deal_id, kind, ts}` on the Redis
  stream `fany.events` so AGENTS_03/05/08 subscribe without a direct call.
- **Checklist + coverage** (`app.py`): data-room checklist auto-marks `received`
  on classification; `GET /documents/{deal_id}/coverage` returns
  analysed / missing / requested statuses consumed by AGENTS_09.

### Contracts published

- `DocumentRef {ulid, deal_id, kind, storage_key, extraction_payload_url}` —
  consumed by AGENTS_03.
- Redis event `document.ingested` on `fany.events`.
- `/documents*` OpenAPI in `docs/api/`.

### Out of scope

- Presidio anonymiser internals (AGENTS_08 owns the service; AGENTS_01 calls it).
- Graph writes (AGENTS_02/03).

### Design + gate

- Docling is python; the service stays pure-python.
- Never log raw document text at INFO; redact at the obs layer.
- M1-gated success criteria: `POST /documents` → 201 + `received`; extraction
  reaches `extracted` within 60s for a ~50-page PDF; re-upload is idempotent;
  blob on disk is ciphertext; `document.ingested` on the Redis stream;
  checklist auto-updates on upload; `/documents/{deal_id}/coverage` reflects
  the checklist. `.env.example` carries `INGESTION_WORKER_CONCURRENCY` and the
  Presidio vars.

## AGENTS_04 slice — Rules Engine (Layer 4)

Owner: AGENTS_04. Scope: a versioned, auditable rules engine that ingests graph
entities from AGENTS_02/03, fires adjustment + flag rules, and emits structured
`Adjustment` + `Flag` records consumed by AGENTS_06 (adjusted financials) and
AGENTS_09 (output). Includes the feedback schema AGENTS_08 writes back to bump
rule versions. PRD decision: Build & own (Category 1) — CFI base rules,
SEC/ESMA literature, practitioner feedback loop.

### Components

- **Rule + release models** (`services/rules/src/fany_rules/rule.py`):
  `Rule {id, version, name, ifrs_ref, cfi_ref?, condition (DSL), action,
  rationale, source}` — versioned, immutable (a new version is a new row);
  `active` membership is decided by the release, not the rule row.
- **Operator vocabulary** (`operators.py`): a small, frozen DSL
  (`and`/`or`/`not`/`constant`/`equals`/`gt`/`lt`/`ratio_gt`/`line_item.*`/
  `relative.value`/`negate`/`abs`/`multiply`/`ratio`). Adding an operator is an
  additive engine version bump; existing rules keep working because operators
  are looked up by name.
- **Evaluator** (`evaluator.py`): walks the DSL tree, records touched graph
  ULIDs on the per-evaluation `Context` so every firing is audit-loggable
  without the rule author doing anything.
- **Pack loader** (`pack.py`): loads YAML rule manifests from
  `data/rules/<pack>/` and validates each against the `Rule` schema + the frozen
  operator vocabulary (an unknown operator is refused at load time so a release
  can never include a rule the engine cannot evaluate).
- **Store** (`store.py`): `RuleStore` protocol with two backends —
  `InMemoryRuleStore` (hermetic tests + dev) and `PostgresRuleStore`
  (production). Append-only by version: `(rule_id, rule_version)` is the
  immutable PRIMARY KEY; release activation flips the prior release's `active`
  flag without deleting it, so rollback is always available. Schema lives in
  `infra/init/rules_schema.sql` (mounted via the compose init volume).
- **Runner + audit bus** (`runner.py`): glues store, evaluator, and the audit
  bus; the single place that publishes `feedback.received` to the Redis stream
  so AGENTS_04's own feedback endpoint and the AGENTS_08 → AGENTS_04 path share
  one code path.
- **API** (`api/app.py`): `GET /rules/releases/current`, `POST /rules/run`,
  `POST /rules/feedback`, `POST /rules/export-training` (gated by
  `TRAINING_EXPORT_ENABLED`).

### Contracts published

- `Adjustment {ulid, deal_id, line_item_ulid, rule_id, rule_version, delta_amount,
  rationale, confidence, ifrs_ref, source_refs[]}`.
- `Flag {ulid, deal_id, target_ulid, rule_id, rule_version, category,
  materiality, confidence, recommended_verification, source_refs[]}`.
- `GET /rules/releases/current` → `{version, rules[]}`;
  `POST /rules/feedback` request/response schema.
- `docs/rules_engine_versioning.md` + `docs/rules_dsl_decision.md` (EU AI Act
  evidence artifacts for AGENTS_11).

### Out of scope

- Specialist agent judgment the rules cannot express (AGENTS_06).
- Audit trail persistence internals (AGENTS_08).

### Design + gate

- Pure-Python evaluation in v1; rule functions are pure + deterministic given
  graph state.
- Confidence = rule-defined weight × data-quality signal (source recency +
  extractor confidence), recorded on the adjustment/flag + audit event.
- Never mutate financials directly; only propose adjustments for AGENTS_06.
- M4-gated success criteria: `docs/rules_dsl_decision.md` delivered + reviewed;
  ≥15 CFI rules active; engine fires deterministically on fixtures; rejected
  feedback stages a new pending version without altering the active release;
  AGENTS_06 can consume `Adjustment[]` + `Flag[]`.

## AGENTS_08 slice — Audit Trail & Feedback Pipeline (Layers 2/3)

Owner: AGENTS_08. Scope: a machine-readable, versioned JSON audit trail
capturing every data point, source document, extraction decision, rule applied,
agent action, and model assumption; the Presidio anonymisation service; and the
practitioner feedback loop that writes back into AGENTS_04's rules engine. PRD
decision: Build & own — "its existence is what allows a firm to use Fany on a
live deal without existential risk."

### Components

- **Audit store** (`services/audit/src/fany_audit/store/base.py`):
  `AuditStore` protocol with `InMemoryAuditStore` (hermetic) and
  `PostgresAuditStore` (production). Append-only: a second write with the same
  `ulid` is rejected (PRIMARY KEY on `audit_events.ulid`); corrections are new
  rows referencing the prior via `extra.corrects`. Schema in
  `infra/init/audit_schema.sql`.
- **AuditEvent envelope** (`packages/fany-config/src/fany_config/audit_event.py`):
  `{ulid, ts, event, actor, deal_id, schema_version, rules_version,
  extractor_version, agent_version, input_ref, output_ref, source_refs[],
  confidence, extra, payload}` — owned by AGENTS_08, imported by every producer
  (AGENTS_01/03/04/05/06/07) without depending on the audit service.
- **Provenance walker** (`ProvenanceWalker`): `GET /audit/trace/{entity_ulid}`
  walks edges (entity → extraction decision → source doc → page/bbox) within
  SLA (≤2s for a single entity on the demo dataset).
- **Feedback pipeline** (`FeedbackPipeline`): `POST /feedback` (reject)
  propagates to AGENTS_04 and creates a pending rule version; the feedback
  itself is an auditable `audit_feedback` row. Append-only except for status
  transitions (`pending → processed`), which are themselves audit events.
- **Anonymiser** (`presidio` integration): `POST /anonymise` on a fixture with
  emails/IBANs returns redacted text with a re-identification mapping; default
  strict for EU (GDPR); PII patterns configurable.
- **Audit exporter** (`AuditExporter`): `GET /audit/export` produces a
  schema-valid + signed JSON export (the future training dataset — PRD moat 1).

### Contracts published

- `AuditEvent` envelope in `packages/fany-config`.
- `GET /audit/events?deal_id=...&since=...` (paginated),
  `GET /audit/trace/{entity_ulid}`, `POST /audit/export`,
  `POST /feedback`, `POST /anonymise`.
- `docs/audit/audit_trail_schema.md` + `docs/audit/presidio_config.md`
  (EU AI Act evidence artifacts).

### Out of scope

- Rule version staging internals (AGENTS_04); AGENTS_08 only writes the
  feedback row + publishes the event.

### Design + gate

- Append-only: never UPDATE/DELETE audit rows; corrections are new rows.
- Audit trail JSON is the future training dataset — schema is stable + rich
  enough to be a fine-tuning source at month 18.
- Success criteria: every adjustment/flag/model assumption has an audit event
  with `source_refs[]` resolvable to a document + page; full provenance chain
  per entity; Presidio redaction round-trips; feedback propagates to AGENTS_04;
  export JSON schema-valid + signed; append-only enforced.

## AGENTS_09 slice — Output Layer (Layer 1 + Layer 2)

Owner: AGENTS_09. Scope: render the three output layers from a deal run — the
one-page deal signal (60 seconds), the analysis pack (20–40 pages) with the
EBITDA bridge waterfall, and the embedded JSON audit-trail reference. Produce
investment-grade PDFs + an Excel export of the financial model. PRD decision:
Layers 1 & 2 are PDF only (not a web dashboard); Excel export mandatory; audit
trail is JSON (AGENTS_08).

### Components

- **Pack service** (`services/output/src/fany_output/pack_service.py`):
  `POST /output/pack` orchestrates the build: pulls adjusted financials from
  the agents harness (AGENTS_05/06), DCF + LBO results from the models service
  (AGENTS_07), the data-room coverage map from ingestion (AGENTS_01), and the
  signed audit export from the audit service (AGENTS_08).
- **Renderers** (`render/` + `templates/`): ReportLab PDF generation + vector
  charting (stack decision in `docs/output_stack.md`); pypdf for the one-page
  count assertion in tests. Sections: adjustment log, EBITDA bridge waterfall,
  one-page deal signal, red-flags report, DCF + LBO model section, coverage map.
- **Excel exporter**: `.xlsx` export of the financial model (openpyxl).
- **Simulator spec**: embeddable sensitivity-simulator spec consumed by
  AGENTS_10.
- **API** (`api/app.py`): `POST /output/pack`, `GET /output/{deal_id}/{kind}.pdf`,
  `GET /output/{run_id}/excel`.

### Contracts published

- `POST /output/pack` response: `{one_page_pdf_url, analysis_pack_pdf_url,
  audit_json_url, excel_url, generated_at, template_version}`.
- Embeddable sensitivity-simulator spec (consumed by AGENTS_10).
- `docs/output/citations.md` (EU AI Act evidence artifact: every number in the
  PDF is citeable to an audit trail entity).

### Out of scope

- The portal simulator UI (AGENTS_10 hosts it; AGENTS_09 renders the spec).
- Audit trail persistence (AGENTS_08).

### Design + gate

- PDF-only for L1/L2 (PRD) — no dashboard here.
- Every number in the PDF is citeable to an audit trail entity (footnote-style
  refs resolvable via `/audit/trace`).
- One-page is genuinely one page (A4/Letter), enforced in tests.
- Materiality threshold configurable per deal
  (`FANY_MATERIALITY_THRESHOLD`, default `0.05`).
- Templates versioned; `template_version` + `rules_version` + `generated_at`
  in PDF metadata (EU AI Act Art. 12 record-keeping).
- Success criteria: `POST /output/pack` on a fixture deal produces two valid
  PDFs + a JSON audit URL; one-page is exactly one page with all PRD elements;
  EBITDA bridge renders reported → adjusted with ≥1 labelled step; red flags
  ranked by materiality with impact + confidence + verification step; every
  displayed number has a citation; Excel export resolves to a valid `.xlsx`.

## AGENTS_11 slice — Wirecard Demo & End-to-End Compliance

Owner: AGENTS_11. Scope: assemble the Wirecard dataset, run the full Fany stack
end-to-end, prove the system surfaces the PRD red flags, and assemble the EU AI
Act compliance evidence pack. This is the single source of truth for "done" per
`PLAN.md §7` (M9 gate). Depends on ALL prior agents.

### Components

- **Dataset** (`data/datasets/wirecard/`): Wirecard AG annual reports 2016, 2017,
  2018 (public filings); at least one external contradicting signal (press /
  short-seller report) for the `CONTRADICTS` linker test; a manifest with
  sources + licence notes.
- **E2E pipeline** (`tests/e2e/test_wirecard.py`): the M9 release gate. Upload
  filings (AGENTS_01) → graph + IFRS normalise (AGENTS_02) → extract + link
  (AGENTS_03) → run rules (AGENTS_04) → run specialists (AGENTS_05/06) →
  models (AGENTS_07) → audit trail (AGENTS_08) → output pack (AGENTS_09).
  Hermetic variant runs every service in-process with in-memory backends; the
  live-container variant is gated by `REQUIRES_INFRA=1`.
- **Red-flags assertion** (`tests/e2e/test_red_flags.py`): asserts each expected
  red flag category appears with confidence + verification step (≥3 of 4 PRD
  red flags surfaced as the documented minimum).
- **Golden snapshot** (`tests/e2e/golden/` + `test_golden_snapshot.py`):
  one-page PDF text + adjusted-financials JSON within tolerance of golden
  (LLM-nondeterminism tolerance documented).
- **Compliance pack** (`docs/compliance/eu_ai_act.md` + `test_compliance_pack.py`):
  maps each EU AI Act high-risk requirement to a concrete artifact; the
  compliance doc references existing artifacts (link checker).
- **Demo script** (`docs/demo/wirecard_demo.md`): walks a PE MD through the
  60-second one-page + drill-down.

### Contracts published

- `make e2e` is the one-command proof of "done" (PLAN §7).
- The compliance evidence pack assembled under `docs/compliance/`.

### Out of scope

- New red-flag categories beyond the four PRD-mandated ones
  (related_party, off_balance_sheet, auditor_language_deviation,
  revenue_cashflow_divergence) — surfaced by AGENTS_04/06.
- Dataset acquisition beyond the Wirecard 2016–2018 filings + one external
  contradicting signal.

### Design + gate

- The E2E test is the release gate; it must run against real containers
  (`REQUIRES_INFRA=1`) for the live variant, and hermetically in-process for CI.
- Dataset size is kept reasonable for CI (subset pages if needed, but the
  red-flag-bearing sections are retained).
- Golden snapshot tolerates LLM nondeterminism; structural equivalence, not
  byte-identity.
- Compliance pack cites, per EU AI Act requirement, the agent + artifact that
  satisfies it.
- M9-gated success criteria: full pipeline run produces a valid
  `AdjustedFinancials`; ≥3 of 4 PRD red flags surfaced; one-page + analysis
  pack PDFs generated; audit trail export JSON valid + signed; compliance pack
  assembled; `docker compose up` then `make e2e` reproduces it.
