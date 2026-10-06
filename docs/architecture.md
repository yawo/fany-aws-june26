# Fany — Architecture

> Living document. Each agent appends to only the slices it owns (PRD cross-cutting mandate).

## 0. Engine correctness contract (REVIEW_OPUS_OCT)

- **One place computes the number.** `fany_config.financials` turns line items
  into Reported EBITDA (per period: explicit EBITDA line, else EBIT + |D&A| from
  the same income statement, cash-flow D&A as fallback; never a multi-year
  sum, never EBIT alone) and Adjusted EBITDA (= reported + Σ in-scope
  deltas). The agents `finalise` node, the output bridge, the models and the
  dashboard read its result.
- **Sign convention.** Values are stored in units of currency; expenses and
  cash outflows are negative; an adjustment delta is its effect on EBITDA, so
  an add-back is positive.
- **Primary statements.** Annual reports repeat lines (management-report
  summaries, segment notes, IFRS-transition tables). Tables titled other than
  as a primary statement are `notes`; within a period the primary P&L is the
  widest P&L table, and the balance sheet / cash flow are those nearest it.
  Only primary P&L lines bridge EBITDA; add-back rules never fire on notes.
- **Reachability.** `load_pack` refuses a rule matching a canonical the
  normaliser never emits or reading an `extra` key extraction never writes.
- **LLM verdicts are used.** Every specialist LLM call grades a deterministic
  flag (`BaseSpecialist.assess`): materiality ±1 band, confidence, rationale +
  hash in the red-flags report.
- **Deployment.** One app process (`infra/app_main.py`): each service on its
  own loopback uvicorn server and event loop, BFF on :8089; compose runs six
  containers. Teams, integrations, branding are in `deferred/`; SAML is off
  unless `FANY_ENABLE_SAML=1`.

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
    dashboard/                # user dashboard aggregation service (AGENTS_12)
    settings/                 # user preferences & settings service (AGENTS_13)
    admin/                    # admin panel service (AGENTS_14)
    auth/                     # auth & RBAC service (AGENTS_15 + AGENTS_16 MFA/SSO)
    billing/                  # Stripe billing service (AGENTS_16)
    teams/                    # teams service (AGENTS_17)
    integrations/             # integrations service (AGENTS_18)
    branding/                 # white-label service (AGENTS_19)
    notifications/             # notification inbox service (PLAN_ADDITION_1 §15)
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
- `infra/Dockerfile.app` — the one app image (every service in one process, `infra/app_main.py`); installs the FalkorDB client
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
    `retrieve_candidates` → `classify_relation` → `write_edges` →
    `enrich_line_items`.
  - `enrichment.py` — disclosure + prior-period line-item enrichment node:
    attaches `extra.prior_value` (from the prior annual report),
    `extra.related_party_amount` (parsed from a related-party footnote via the
    QUALIFIES edge the linker wrote), and `extra.one_off` (from a one-off /
    restructuring disclosure) so the downstream rules + specialists fire
    without a test-side helper. Idempotent on resumed runs.
  - `embeddings.py` — BGE3 local path (sentence-transformers, degrades to a
    deterministic hash embedder when the model is unavailable) + Cohere
    embed-v3 routed through `fany_llm.create_embeddings` (the `embeddings` LLM
    category) so the call gets the same cost tracking as every chat call
    (`USE_COHERE_EMBED=1`).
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
- The M9 E2E gate (`make e2e` / `tests/e2e/test_wirecard_synthetic.py`) passes against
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
| `/bff/dashboard/{summary,pipeline,recent-analyses,usage}` | AGENTS_12 | User dashboard: deal pipeline, recent analyses, usage stats |
| `/bff/settings`, `/bff/settings/{notifications,analysis,exports,appearance}` | AGENTS_13 | User preferences + per-section updates |
| `/bff/notifications{,/unread-count,/read-all,/{id}/read,/preferences}` | §15 | Notification inbox + preferences (PLAN_ADDITION_1) |
| `/bff/admin/{users,organizations,licenses,features,audit-logs,system/*}` | AGENTS_14 | Admin panel: users, orgs, licenses, feature flags, audit logs, system config |

Auth (v1): signed HMAC bearer tokens (`docs/portal_auth.md`). 401 without a
token; 403 cross-deal. OIDC is the documented production upgrade path.

### 10.2 SPA

React 19 + TypeScript + Vite. No heavyweight UI framework (plain CSS + accessible,
WCAG-AA-minded components). Tabs: Dashboard, Workspace, Checklist, Graph, Simulator, Red
flags, Audit. Run status polled (`usePolling`); simulator debounced
(`useDebouncedValue`, 400 ms). Bundle ~220 kB / ~69 kB gzip.

### 10.3 Containers

| Service | Image | Port |
| :-- | :-- | :-- |
| portal (BFF) | in-process in `app` (`infra/Dockerfile.app`) | 8089 |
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
- **E2E pipeline** (`tests/e2e/test_wirecard_synthetic.py`): the M9 release gate. Upload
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


## 12. AGENTS_12 slice — User Dashboard

Owner: AGENTS_12. Scope: a `services/dashboard` FastAPI aggregation service
(workspace member `fany-dashboard`) plus `/bff/dashboard/*` routes on the
portal BFF and a `Dashboard` SPA component. Pure aggregator: it fans out to
ingestion (deals + documents), agents (runs), audit (last-activity), and output
(one-page PDF URL) and owns no database state of its own.

### Components

- **Aggregation service** (`services/dashboard/src/fany_dashboard/`):
  `GET /dashboard/summary`, `/dashboard/pipeline`, `/dashboard/recent-analyses`,
  `/dashboard/usage`. Principal derived from `X-Principal-Id` / `X-Client-Id`
  / `X-Deal-Ids` headers forwarded by the portal BFF (never trusted from the
  browser). Robust to partial upstream outages: each fan-out records a
  `degraded[]` list rather than raising.
- **BFF routes** (`services/portal/.../api/app.py`): auth-required
  `/bff/dashboard/*` wrappers that resolve the `Principal` from the bearer
  token and forward principal id + client id + deal allow-list as server-side
  headers, exactly as the BFF scopes ingestion/uploads.
- **SPA component** (`portal/src/components/Dashboard.tsx`): hero summary,
  deal-pipeline columns (pending/in_progress/completed), recent-analyses list
  with one-page PDF links, usage bar + overage flag, and quick actions
  (New deal, Upload document, Export all analyses).

### Containers

| Service | Image | Port |
| :-- | :-- | :-- |
| dashboard | in-process in `app` (`infra/Dockerfile.app`) | 8090 |

Not exposed on the host network; only the portal BFF reaches it. v1 license
tier + included-deal allowance come from env (`FANY_LICENSE_TIER`,
`FANY_LICENSE_DEALS_INCLUDED`); AGENTS_16 swaps in a Stripe-backed
`LicenseSource` without touching the service.

### Reused contracts

- Deal status vocabulary: ingestion `deals.status` enum (`pending` /
  `in_progress` / `completed`) — no second vocabulary on the dashboard.
- EBITDA-adjustment delta %: derived from each run's
  `AdjustedFinancials` exactly as AGENTS_09 derives it.
- One-page signal: `fany_output.contracts.signal_for` (imported, not
  re-implemented) so the dashboard and the PDF never disagree.

## 13. AGENTS_13 slice — Settings Service & UI

Owner: AGENTS_13. Scope: a `services/settings` FastAPI service (workspace
member `fany-settings`) that stores per-user preferences plus
`/bff/settings/*` routes on the portal BFF and a `Settings` SPA page. Depends
on AGENTS_12 (dashboard SPA shell + BFF scoping posture) and AGENTS_15 (auth
principal — v1 reuses the portal BFF's signed-token `Principal`).

### Components

- **Preferences service** (`services/settings/src/fany_settings/`):
  `GET /settings` (full envelope) + `PUT /settings/{notifications,analysis,
  exports,appearance}` (per-section merge). User id derived from the
  `X-User-Id` header forwarded by the portal BFF (never trusted from the
  browser). Hermetic by default: in-memory store when no postgres DSN is
  configured; the postgres backend is constructed lazily (mirrors AGENTS_08).
- **BFF routes** (`services/portal/.../api/app.py`): auth-required
  `/bff/settings/*` wrappers that resolve the `Principal` from the bearer
  token and forward the user id as `X-User-Id`. Section bodies are validated
  with the `fany_settings` Pydantic models so an invalid enum value 422s at
  the BFF before the settings service is called.
- **Analysis-defaults seam (§3.1)**: `POST /bff/agents/run` fetches the user's
  `analysis_defaults` from the settings service and merges them into the run
  body; a per-analysis body overrides individual fields. The settings fan-out
  is best-effort — a settings outage never blocks a run (logged + skipped).
- **SPA page** (`portal/src/components/settings/`): `NotificationsSection`,
  `AnalysisDefaultsSection`, `ExportFormatsSection`, `AppearanceSection`
  (theme applies immediately via `applyTheme()`), and `IntegrationsSection`
  (placeholder for M11+ API keys / webhooks / data-room connectors).

### Containers

| Service | Image | Port |
| :-- | :-- | :-- |
| settings | in-process in `app` (`infra/Dockerfile.app`) | 8091 |

Not exposed on the host network; only the portal BFF reaches it. The postgres
schema lives in `infra/init/settings_schema.sql` (one row per user, sections
as JSONB columns).

### Reused contracts

- Preference enums (`depth`, `currency`, `theme`, `flag_threshold`, ...) are
  `Literal` types shared between the Python service and the TypeScript SPA so
  the two never disagree on the allowed values.
- Appearance helpers (`applyTheme`, `formatDate`, `formatNumber`) live in
  `portal/src/lib/bff.ts` so every component formats dates/numbers through the
  same user preference.

## 14. AGENTS_14 slice — Admin Panel

Owner: AGENTS_14. Scope: a `services/admin` FastAPI service (workspace member
`fany-admin`) that manages users, organizations, license tiers, feature flags,
admin audit logs, and system configuration, plus `/bff/admin/*` routes on the
portal BFF and an `Admin` SPA page. Depends on AGENTS_13 (settings SPA shell +
BFF scoping posture), AGENTS_08 (audit trail — every admin action is also
emitted as an `AuditEvent`), and AGENTS_15 (auth principal — v1 reuses the
portal BFF's signed-token `Principal` + a header-based role seam).

### Components

- **Admin service** (`services/admin/src/fany_admin/`):
  `GET /admin/users` (paginated + role/status/org filters), `POST /admin/users/
  invite` (pending user + mocked email), `PUT /admin/users/{id}/{role,status}`,
  `POST /admin/users/{id}/reset-password`, `POST /admin/users/bulk-deactivate`,
  `GET /admin/users/export` (CSV);
  `GET /admin/organizations` + `POST` + `PUT /{id}` + `PUT /{id}/credits`
  (set/add/subtract, clamps at zero) + `PUT /{id}/tier` +
  `GET /{id}/{users,deals}`;
  `GET /admin/licenses/tiers` + `PUT /admin/licenses/tiers/{name}`;
  `GET /admin/features` + `PUT /admin/features/{id}` (global + rollout %) +
  `PUT/DELETE /admin/features/{id}/orgs/{org_id}` (per-org override);
  `GET /admin/audit-logs` (filterable) + `GET /admin/audit-logs/stream` (SSE)
  + `GET /admin/audit-logs/export` (CSV);
  `GET /admin/system/{status,storage,llm-providers,maintenance}` +
  `PUT /admin/system/maintenance`.
  All `/admin/*` endpoints require the `admin` role via `require_admin`
  (401 without the BFF-stamped `X-User-Id`/`X-User-Role`, 403 for non-admin).
  Hermetic by default: in-memory store when no postgres DSN is configured; the
  postgres backend is constructed lazily (mirrors AGENTS_08/13).
- **BFF routes** (`services/portal/.../api/app.py`): auth-required
  `/bff/admin/*` wrappers that resolve the `Principal` from the bearer token,
  look up the role from the admin service, and forward both as `X-User-Id` /
  `X-User-Role` (server-side scoping — the admin service is never exposed to
  the browser; mirrors AGENTS_12/13).
- **SPA page** (`portal/src/components/admin/AdminPanel.tsx`): one screen
  with a sub-section nav (users / organizations / licenses / features / audit
  / system). Each section loads through the BFF and degrades to a clear error
  on 401/403. The system section surfaces the service-health grid, LLM
  providers, and the maintenance-mode toggle.

### Maintenance mode (AGENTS_14 §8)

`PUT /admin/system/maintenance` toggles a process-wide maintenance flag (also
recorded as a `system.maintenance_enabled` / `system.maintenance_disabled`
audit event). When maintenance is on, an HTTP middleware blocks every
`/admin/*` endpoint for non-admin callers with **503** (`Retry-After: 300`),
so the platform reads "down for maintenance" to analysts while admins keep
working. The toggle endpoint itself stays reachable (returns 403 for
non-admin, not 503) so an admin can always turn maintenance back off.
`/healthz` and `/readyz` are never gated.

### Audit trail integration (AGENTS_14 §4)

Every admin action emits **two** audit records: a row in the local
`audit_logs` table (the admin-facing trail, queried by
`GET /admin/audit-logs` + streamed by `/admin/audit-logs/stream`) **and** an
`AuditEvent` published to the AGENTS_08 trail over HTTP (best-effort — a
failed publish never crashes the admin action). The AGENTS_08 emission uses
the closed-vocabulary `AuditEventType` members
(`user.invited`, `organization.created`, `feature.enabled`,
`system.maintenance_enabled`, ...). The two trails stay consistent because
the admin panel reads its own `audit_logs` for a fast, filterable view, while
the canonical, versioned, append-only trail is the one a downstream auditor
signs + exports via AGENTS_08.

### Feature flag resolution (AGENTS_14 §5)

`AdminStore.is_feature_enabled(feature_name, org_id)` resolves a flag for an
org: an org-specific override wins; otherwise the global flag + a
deterministic rollout-percentage check (sha256 of `org_id` % 100 < rollout %)
decide. The four seeded flags (`portfolio_monitoring`, `dcf_model`,
`lbo_model`, `experimental_agents`) and the three license tiers (`starter`,
`professional`, `enterprise`) mirror `infra/init/admin_schema.sql`.

### Containers

| Service | Image | Port |
| :-- | :-- | :-- |
| admin | in-process in `app` (`infra/Dockerfile.app`) | 8092 |

Not exposed on the host network; only the portal BFF reaches it. The postgres
schema lives in `infra/init/admin_schema.sql` (users / organizations /
license_tiers / audit_logs / feature_flags / feature_flag_overrides).

### Reused contracts

- `AuditEvent` envelope + `AuditEventType` (AGENTS_08): admin actions publish
  to the canonical trail via `HttpAuditEventSink` (or `NullAuditEventSink` in
  tests); the local `audit_logs` table is the admin-facing mirror.
- `Principal` (AGENTS_10/15): the portal BFF resolves the bearer token to a
  principal, looks up the role from the admin store, and forwards it as
  server-side headers — the admin service never trusts a browser-supplied
  role.
- `fany_obs.build_health_app`: `/healthz` + `/readyz` reuse the shared health
  factory so the admin service is consistent with every other fany service.

## AGENTS_16 — Billing & MFA

> M10. Extends the AGENTS_15 auth service with TOTP MFA + SSO (SAML/OIDC) and
> adds a standalone billing service (`services/billing`) that owns
> subscription state + invoice history. See `docs/billing_mfa.md` for the
> full contract.

### New service: billing (`services/billing`, port 8094)

- Owns `billing_accounts`, `billing_history`, and a read-side mirror of
  `license_tiers` (the admin service keeps the canonical tier matrix; the two
  are kept in sync by the shared `infra/init` seed).
- Hermetic by default: `InMemoryBillingStore` + `MockStripeClient` when
  `BILLING_DATABASE_URL` / `STRIPE_SECRET_KEY` are unset (mirrors the
  AGENTS_08/13/14/15 posture). The `LiveStripeClient` is a thin wrapper over
  the `stripe` SDK with idempotency keys (§5) derived from the org id.
- Credit allocation on `invoice.paid` is additive on
  `organizations.deal_credits_remaining`; the postgres backend fans the
  allocation out to the admin service (`PUT /admin/organizations/{id}/credits`).
- Webhook signature verification is the single seam (`StripeClient`); a bad
  signature is a 400 (success criterion: "Stripe signatures always verified").
- Notifications (`billing.payment_failed`, `credit.low`) are best-effort fan-
  out via the `NotificationSink` protocol (§2.10); the `NullNotificationSink`
  is the hermetic default.

### Auth service extensions (AGENTS_16 §2.2 + §2.7 + §2.8)

- `user_mfa` + `sso_configurations` tables (additive over AGENTS_15; the
  AGENTS_15 surface stays unchanged when the store does not implement them).
- `TotpService` (`pyotp`, RFC 6238) + `SamlService` (deterministic XML parse;
  `python3-saml` is the documented production upgrade) + `OidcService`
  (thin `httpx` OAuth2/OIDC client).
- MFA secret + SSO config encrypted at rest (AES-256-GCM,
  `fany_auth.services.crypto`); backup codes bcrypt-hashed (cost 12),
  returned plaintext once, single-use.
- `POST /auth/login` returns `{"mfa_required": true, ...}` when the account
  has MFA enabled; the SPA prompts for the TOTP code and POSTs
  `/auth/login/mfa` (TOTP or backup code).

### BFF + SPA

- The portal BFF proxies billing flows through `/bff/billing/*` and
  `/bff/admin/billing/*`, resolving the principal from the bearer token and
  forwarding it as `X-User-Id`/`X-User-Role`/`X-User-Org` (the same scoping
  seam as the admin service). MFA flows hit `/auth/mfa/*` directly on the
  auth service (the IdP); the Vite dev proxy mounts `/auth` so the SPA shares
  one origin in development.
- New SPA sections: Settings → Billing (`BillingSection`) + Settings →
  Security (`SecuritySection`); AdminPanel → Billing (`AdminBillingSection`).

## AGENTS_15 — Auth & RBAC

> M8.5. The single source of truth for the principal claim set the portal
> BFF + admin/billing/teams/integrations/branding/notifications services
> verify against. See `docs/auth.md` for the full contract.

### New service: auth (`services/auth`, port 8093)

- Owns `users`, `sessions`, `password_resets`, and the AGENTS_16 `user_mfa` +
  `sso_configurations` tables (additive; schema in
  `infra/init/auth_schema.sql`).
- `POST /auth/{login,logout,refresh}`, `GET /auth/me`, password reset +
  change flows, Google OAuth (`GET /auth/google{,/callback}`,
  `POST /auth/google/mobile`), and self-registration (disabled by default).
- JWT service (`fany_auth.services.jwt_service`): HS256 access tokens (15 min,
  claim set `sub,email,role,org_id,permissions,iat,exp,jti`) + single-use
  refresh tokens (7 d, `sid` claim). `decode_access_token` is the single verify
  seam every protected route depends on (RS256 is the documented upgrade).
- `CurrentUser` + `get_current_user` middleware is the single verify path;
  `require_permission` / `require_role` / `require_org_access` RBAC deps build
  on it. Cross-org access → 403; expired/tampered tokens → 401.
- Argon2id password hashing (OWASP-recommended; supersedes the spec's bcrypt
  suggestion, documented in `services/auth/.../password_service.py`).
- Hermetic by default: in-memory user + session stores seed
  `admin@fany.example` / `analyst@fany.example` so `POST /auth/login` works
  out of the box; postgres backend lazy-constructed from `AUTH_DATABASE_URL`.

## AGENTS_17 — Teams

> M11. Team management with sub-organizations, team leads, granular
> permissions, and deal assignment.

### New service: teams (`services/teams`, port 8095)

- Owns `teams`, `team_members`, `permissions`, `role_permissions`,
  `team_permissions`, and the `deals.team_id` link (schema in
  `infra/init/teams_schema.sql`). `organizations` is owned by admin (AGENTS_14),
  `users` by auth (AGENTS_15); the teams store reads ids through membership.
- Roles: member / lead / admin with the §12.2 permission matrix
  (`ROLE_PERMISSIONS`); direct team-level grants are the additive admin
  surface. `PermissionResolver` merges org-admin → team role → team grants.
- Routes: team CRUD, membership (add/change-role/remove/list/available), deal
  assignment, permission grants + the closed permission vocabulary
  (`GET /teams/permissions`). BFF mirrors as `/bff/teams/*`.
- Hermetic by default: in-memory teams store seeds the permission vocabulary +
  role matrix (mirrors the SQL seed) so the service is usable without a live
  postgres/admin/auth service. `require_team_permission` is the RBAC dependency
  (admins short-circuit; non-members get 403).

## AGENTS_18 — Integrations

> M11–M12. Webhooks, data-room connectors, and API-key management for
> external integrations.

### New service: integrations (`services/integrations`, port 8096)

- Owns `webhooks`, `webhook_deliveries`, `data_room_connections`,
  `data_room_documents`, `api_keys`, `api_key_usage` (schema in
  `infra/init/integrations_schema.sql`).
- Public API surface `/api/v1/*` behind API-key middleware
  (`Authorization: Bearer fany_...`); the BFF mirrors the operator surface as
  `/bff/integrations/{webhooks,data-rooms,api-keys}/*`.
- Webhook delivery with HMAC signature (`X-Fany-Signature`) + retry/backoff
  (`WEBHOOK_RETRY_DELAYS`); data-room sync (Datasite, Intralinks, Ansarada,
  Google Drive, SharePoint) with document import; API-key CRUD + usage.
- Hermetic by default: in-memory integrations store + mock data-room
  providers when `INTEGRATIONS_DATABASE_URL` / `FANY_DATAROOM_LIVE` are unset
  (mirrors AGENTS_08/13/14/15/16/17).

## AGENTS_19 — White-label

> M12. Custom branding, custom domains, and email templates for white-label
> deployments. See `docs/custom_domains.md` for the DNS/TLS/routing contract.

### New service: branding (`services/branding`, port 8097)

- Owns `brand_configurations`, `custom_domains`, `custom_email_templates`,
  `brand_assets` (schema in `infra/init/branding_schema.sql`).
- Brand config CRUD + logo upload (light/dark), custom domains (DNS verify +
  TLS provision via ACME), email templates (custom override + default
  fallback + preview render). `BrandResolver.resolve_by_domain` only serves
  `active` domains.
- Hermetic ACME client short-circuits to `active` when no
  `ACME_ACCOUNT_KEY_PATH` is configured (dev/tests); the production client
  provisions a real Let's Encrypt cert.
- BFF mirrors as `/bff/branding{,/domains,/email-templates}/*`; the branding
  service is browser-only behind the portal BFF.

## §15 — Notification System

> M10 (PLAN_ADDITION_1 §15). Standalone per-user notification inbox + queue;
> email, in-app, and webhook notifications. The billing service's
> `NotificationSink` (AGENTS_16 §2.10) fans `billing.payment_failed` +
> `credit.low` events into this service; admin broadcasts use the same
> `/emit` seam for `system.maintenance`.

### New service: notifications (`services/notifications`, port 8098)

- Owns `notification_preferences` + `notifications` (schema in
  `infra/init/notifications_schema.sql`). `users` is owned by auth (AGENTS_15);
  the notifications store reads ids through the rows it owns (mirrors the
  AGENTS_16 billing store posture).
- Closed §15.2 notification type vocabulary (`analysis.completed`,
  `flag.detected`, `deal.invited`, `team.invited`, `credit.low`,
  `billing.renewal`, `system.maintenance`); a writer emitting anything
  outside the set is a 422.
- §15.3 endpoints: `GET /notifications` (paginated), `POST /notifications/{id}/read`,
  `POST /notifications/read-all`, `GET /notifications/unread-count`, plus the
  supporting `GET/PUT /notifications/preferences` and the service-to-service
  `POST /notifications/emit` (admin-only at the API boundary; a
  service-to-service token is the documented production upgrade, mirroring the
  AGENTS_18 API-key middleware). A user who turned off `in_app_enabled` gets no
  row (the email fan-out is a separate, future seam — v1 ships the in-app inbox
  + the persistence seam the email/webhook worker will read from).
- Hermetic by default: in-memory store seeds the documented default
  preferences so the service is fully functional without a live postgres
  (mirrors AGENTS_08/13/14/15/16/17). `NotificationService` is the single seam
  the BFF + billing `NotificationSink` call into.
- BFF mirrors as `/bff/notifications{,/unread-count,/read-all,/{id}/read,/preferences}/*`;
  SPA inbox at `portal/src/components/Notifications.tsx`. The billing service
  fans into `/notifications/emit` when `NOTIFICATIONS_BASE_URL` is set
  (`HttpNotificationSink`); the `NullNotificationSink` is the hermetic default.

## Schema Migrations

### Current: Manual SQL in infra/init/*.sql

All database schemas are initialised from `.sql` files under `infra/init/`.
Each service owns its schema file (e.g., `audit_schema.sql`, `auth_schema.sql`),
and the postgres container applies them on first startup via its init
mechanism (`/docker-entrypoint-initdb.d/`).

**Process (v1):**

1. Edit or add a `.sql` file under `infra/init/` (DDL only: CREATE TABLE,
   ALTER TABLE ADD COLUMN, CREATE INDEX). Follow the additive convention:
   never DROP or rename an existing column/table (audit trail + rollback).
2. Run `docker compose down -v` to remove the old volume, then
   `docker compose up -d` to re-create the database with the new schema.
3. Verify with service-specific tests (`make test`) and the E2E gate
   (`make e2e`).

**Limitations:** No roll-forward migrations, no version tracking, no
production-safe upgrade path. Suitable only for dev/CI while the schema
is stabilising (M1–M9).

### Recommended upgrade: Alembic

When schema changes become frequent (multiple per sprint) or production
rollout requires zero-downtime migrations, adopt Alembic:

- Add an `alembic/` directory at workspace root with `alembic.ini`,
   `env.py`, and per-service version directories (`alembic/versions/audit/`,
   `alembic/versions/auth/`, etc.).
- Each migration script is auto-generated (`alembic revision --autogenerate`)
   then hand-verified (additive-only, index concurrently for large tables).
- CI runs `alembic upgrade head` after `docker compose up`; production
   deploys run migrations before the new service version starts.
- Keep `infra/init/*.sql` as the seed for fresh databases (alembic
   `offline` mode renders these); alembic migrations handle incremental
   upgrades.

### Upgrade path for production schema versioning

1. **M12 (post-MVP):** Add Alembic to the workspace; generate initial
   migrations from the current `infra/init/*.sql` snapshot; verify CI
   (`alembic upgrade head` passes).
2. **M13–M14:** Freeze `infra/init/*.sql` (no further direct edits);
   all schema changes go through Alembic migrations. Add a CI check that
   `alembic revision --autogenerate` produces no drift.
3. **M15+:** Add zero-downtime migration SOP: backwards-compatible
   DDL (add nullable column → deploy service → backfill → make
   non-nullable), `CREATE INDEX CONCURRENTLY`, and a staging-environment
   dry-run before production. Document per-service migration order
   (auth → admin → billing → ...) to satisfy foreign-key deps.

The `infra/init/*.sql` files remain the source of truth for fresh
provisioning (dev/CI fresh start, new customer tenants); Alembic owns
versioned incremental upgrades (production rollout, CI incremental).
