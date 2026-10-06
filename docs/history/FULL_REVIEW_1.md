# Fany — Full Implementation Review #1 (against PRD.md)

> Authoritative state: the current worktree at `/home/yawo/code/fany` as of
> 2026-06-29. This is a from-scratch, evidence-based review of the **entire**
> implementation against `PRD.md` (the product + business spec) and the
> derived `PLAN.md` / `EXEC.md` execution contracts. Prior reviews
> (`docs/review/PLAN_REVIEW.md`, `PLAN_REVIEW_2.md`,
> `PLAN_ADDITION_1_REVIEW.md`) are referenced where they closed specific
> gaps; this review re-verifies them and extends scope to items those reviews
> did not cover (business architecture, LLM provider wiring, Presidio
> container, LLM cost tracking, feedback consumer loop, tenant isolation,
> production-readiness vs. the "24–72h" PRD promise).
>
> This document is written **for the next AI agents** to act on. Every
> finding has: severity, evidence (file:line), what is wrong, and a concrete
> fix. "Demo-green vs prod-red" gaps are flagged explicitly because the PRD's
> promise is a *production* engine for European mid-market PE, not a CI
> demo.

## Verification baseline (re-run for this review)

Commands run from the repo root on the unmodified worktree:

- `uv run ruff check packages services tests` — **All checks passed**.
- `uv run mypy --strict packages` — **Success: no issues in 20 source files**.
- `uv run mypy --strict` on the 8 core services (ingestion, graph, agents,
  models, audit, output, portal, rules) + the 9 platform services
  (dashboard, settings, admin, auth, billing, teams, integrations, branding,
  notifications) — **Success, no issues (308 source files total)**.
- `uv run pytest tests/e2e/test_wirecard.py tests/e2e/test_red_flags.py -v`
  — **17 passed, 1 skipped** (the skip is the
  `REQUIRES_INFRA=1` live-container variant, skipped by design).
- `uv run pytest tests --co` — **772 tests collected**; the hermetic unit
  + e2e suites pass (the `tests/infra/*load*` and `REQUIRES_INFRA=1`
  variants are skipped without infra).
- `cd portal && npx vitest run` — **30 passed across 9 files**.
- `docker compose -f infra/docker-compose.yml config --quiet` — exit 0
  (verified by prior reviews; not re-run here).

The M9 gate (`make e2e` / `tests/e2e/test_wirecard.py`) is green hermetically
and surfaces **all four** PRD red flags
(`related_party_concentration`, `revenue_cashflow_divergence`,
`off_balance_sheet`, `auditor_language_deviation`) plus
`goodwill_impairment_risk`. The single source of truth for "done"
(`PLAN.md §7`) is green.

So: the implementation is **broadly faithful to the PRD architecture** and
**the M9 demo gate passes**. What follows is the gap analysis the next agents
should close to turn "demo green" into "production green" — grouped by PRD
layer/area, ordered by severity.

---

## Severity legend

- **P0 (production blocker):** the system cannot run a real PE deal
  end-to-end against live infra without this; or a PRD mandate is structurally
  unmet.
- **P1 (prod-readiness gap):** the hermetic path works; flipping a flag or
  pointing at live infra either crashes, silently degrades, or breaks a PRD
  invariant.
- **P2 (fidelity / hardening):** letter-of-PRD deviations, missing
  observability, missing tests, or documentation drift. Not a blocker but
  compounds technical debt.
- **P3 (polish / non-blocking):** cosmetic, deprecated deps, fragile mocks.

---

## A. PRD business architecture vs. implementation

The PRD is, first, a **business** document (ICP, moat, revenue, build-vs-partner).
Most of it is intentionally out of code scope, but a few business-side
mandates do have implementation consequences:

### A1 — Portfolio monitoring (Moat 3 + Revenue model) is not even scaffolded — P2

**Evidence**
- PRD "Revenue model": "Portfolio monitoring at EUR 800 per company per month
  as recurring base." PRD Moat 3 ties workflow lock-in to "portfolio
  monitoring uses Fany-normalised financials as the baseline."
- `PLAN.md §8` declares M10 (portfolio monitoring) as "Future" and notes
  "data model must support recurring snapshots from today (AGENTS_12
  dashboard renders current state; recurring snapshots are post-MVP)".
- `services/dashboard/src/fany_dashboard/clients.py:309` references a
  "snapshot so this is cheap when the pack is already cached" — but that is a
  per-deal snapshot, not a recurring company-level snapshot. There is no
  `portfolio_company`, `covenant`, or `recurring_snapshot` table anywhere
  in `infra/init/`.
- The only `portfolio_monitoring` reference is a seeded **feature flag**
  (`docs/architecture.md:1006`) — a flag with nothing behind it.

**What's wrong**
The PRD's year-2 recurring revenue line and the workflow-lock-in moat depend
on a data model that does not exist. The PLAN defers it explicitly, so this
is a **known** deferral, not an oversight — but it means the year-2 revenue
thesis has no schema today, which the PLAN itself says should exist ("data
model must support recurring snapshots from today").

**Fix**
Add a minimal `portfolio_companies` + `portfolio_snapshots` + `covenants`
schema in `infra/init/` (additive; no service must implement it now), plus a
`POST /portfolio/{company_id}/snapshot` stub on the dashboard service that
records a Fany-normalised baseline. This keeps the year-2 migration a config
change, not a schema rewrite. Mark the endpoint `503 Not Implemented` until
the snapshot writer lands.

### A2 — Per-deal engagement billing is only partly wired — P2

**Evidence**
- PRD "Revenue model": "Per-deal engagement year one ... Annual retainer with
  deal credits from year two."
- `services/ingestion/src/fany_ingestion/models.py:54` (`Deal`) carries
  `status` + `completed_at` — good, this is the billing hook.
- `services/billing/` exists with Stripe checkout + subscription + credit
  allocation, but credit allocation keys on `invoice.paid` (subscription
  billing), not on `deal.completed_at` (per-deal engagement). The per-deal
  metering path (consume one credit when a deal's adjusted-financials run
  completes) is absent — there is no subscriber to `deal.completed` in the
  billing service.

**What's wrong**
Year-one pricing is **per deal**, but the metering that would debit a credit
on deal completion does not exist. The billing service can sell a
subscription and grant credits, but it cannot *spend* a credit per deal.

**Fix**
Add a `deal.completed` audit-event subscriber in the billing service (mirror
the `feedback.received` Redis-stream pattern) that debits one credit per
completed deal against `organizations.deal_credits_remaining`, emits a
`billing.credit.debit` audit row, and fans a `credit.low` notification when
the balance crosses the threshold (the `NotificationSink` seam already
exists). Wire the agents harness to publish `deal.completed` on
`AdjustedFinancials.status == completed`.

### A3 — "Co-development anchor client" workflow has no surface — P3 (out of scope, noted)

The PRD's go-to-market thesis (one anchor PE firm, 6 months discounted, then
commercial terms) is business-side and correctly out of code scope. The only
implementation implication — the feedback loop must be first-class so the
anchor client's verdicts compound into the rules engine — **is** implemented
(`services/audit/src/fany_audit/feedback/pipeline.py`,
`services/rules/src/fany_rules/runner.py:114`). No action; noted for
completeness.

---

## B. Layer 1 — Ingestion & document management

### B1 — Presidio real-HTTP path now exists, but the Presidio container is absent — P1

**Evidence**
- Round-2 review (`docs/review/PLAN_REVIEW_2.md` NEW-GAP-3) flagged the real
  Presidio HTTP client as a `NotImplementedError` stub. That is **fixed**:
  `services/ingestion/src/fany_ingestion/presidio.py:84` (`_presidio_http`)
  now POSTs to `{presidio_endpoint}/anonymise`, parses
  `AnonymiseResponse`, and fails closed (`RuntimeError` → 502, never leaks
  PII). The audit-service path
  (`services/audit/src/fany_audit/anonymise/service.py`) has the same real
  client + mock fallback.
- **But**: there is **no `presidio` service** in
  `infra/docker-compose.yml` (grep `^  [a-z]` lists postgres, falkordb,
  minio, redis, arq-scheduler, deer-flow, smoke, + the 11 fany services —
  no `presidio:`). `PRESIDIO_ENDPOINT` defaults to
  `http://presidio:5000` (`infra/.env.example:63`), which resolves to nothing
  in compose. `docs/audit/presidio_config.md:77` says "AGENTS_00 owns the
  image" — AGENTS_00 did not ship it.

**What's wrong**
Flipping `PRESIDIO_ENABLED=true` in production now makes the call (good), but
it hits a non-existent host and every anonymise call returns 502. The GDPR
"default-strict" posture is therefore *untestable* against real Presidio —
the live integration test
(`tests/e2e/test_presidio_integration.py::test_live_presidio_pipeline`) is
skipped without infra and would fail today.

**Fix**
Add a `presidio` service to `infra/docker-compose.yml` (image:
`mcr.microsoft.com/presidio-analyzer:latest` + a `presidio-anonymizer`
sidecar, or a single combined image; expose `:5000`). Add a healthcheck. Add
`PRESIDIO_ENABLED=true` to a `docker-compose.prod.yml` override (or document
the flip in `docs/audit/presidio_config.md`). Then un-skip
`test_live_presidio_pipeline` and run it in `make e2e-infra`.

### B2 — Ingestion upload runs Docling extraction synchronously in the request — P1

**Evidence**
- `services/ingestion/src/fany_ingestion/app.py:139` (`upload_document`):
  `content = await file.read()` then `result = extract(...)` (Docling OCR) +
  `classify(...)` all inline in the request handler before the 201 response.
- `infra/.env.example` ships `INGESTION_WORKER_CONCURRENCY=2` (line ~174) but
  no worker is wired — the var is read nowhere in `services/ingestion`.

**What's wrong**
Docling on a 50-page annual report takes seconds-to-minutes; running it
inline in the HTTP request blocks the worker and violates the PRD "24–72h"
SLA under concurrent load (the M9 demo is hermetic on tiny fixtures, so this
is invisible at the gate). The `INGESTION_WORKER_CONCURRENCY` env var implies
an async worker was intended but never built.

**Fix**
Move extraction to the arq queue: `upload_document` writes the encrypted blob
+ a `documents` row with `status=pending`, enqueues a
`ingestion.extract_document` job, returns 201 immediately with the doc ULID.
Add the arq task in `infra/arq_worker.py` (or a dedicated `Dockerfile.arq`
worker for ingestion). The portal already polls `/documents` for status, so
the client contract is unchanged. Add a `make load-test`-gated test that
asserts upload returns <2s on a 50-page fixture while extraction completes
asynchronously.

### B3 — Docling is an optional extra; the fallback path is pypdf text-only — P2

**Evidence**
- `services/ingestion/src/fany_ingestion/extractor.py:43` (`_has_docling`):
  Docling is imported lazily; when absent, `_extract_with_pypdf` runs and
  produces **text blocks only, no tables** (`extractor.py:99` — tables list
  stays empty).
- `pyproject.toml:24` declares `docling = ["docling>=2.30,<3"]` as an extra;
  `infra/Dockerfile.ingestion` runs `uv sync --all-extras --all-packages`
  (so Docling is installed in the container), but the local dev `uv sync`
  path does not install it by default.

**What's wrong**
The PRD Layer 1 decision ("License & integrate. Docling.") is met in the
container but the *fallback* path silently drops every table — and financial
statements are mostly tables. A dev running `uv sync` (no extras) + `make
test` gets a graph with no `LineItem` nodes from tables, which means the
rules engine + specialists have nothing to act on. The hermetic Wirecard
fixtures are pre-extracted JSON, so the M9 gate never exercises the real
Docling path.

**Fix**
Two-part: (a) make Docling a **required** dependency in
`services/ingestion/pyproject.toml` (not an extra), since the PRD mandates it
and the container already installs it; or (b) keep it optional but make the
fallback path clearly *inferior* — log a warning, set
`extraction.confidence` low, and mark the doc `status=extracted_degraded` so
downstream confidence aggregation reflects it. Recommend (a); Docling is the
chosen tool, not an optional one.

### B4 — No upload size / MIME guard — P2

**Evidence**
- `upload_document` (`app.py:139`) reads the whole `UploadFile` into memory
  with no `content-length` check, no MIME allow-list, no virus scan.

**What's wrong**
A 2GB upload OOMs the worker; a `.exe` "annual report" is happily encrypted
and stored. The PRD's "well-architected: secure" mandate is unmet on the
ingestion boundary.

**Fix**
Add `MAX_UPLOAD_BYTES` (env, default 100MB), a MIME allow-list
(`application/pdf`, the Excel/Office types, `image/*` for scanned docs), and
reject early with 413/415. Optionally wire ClamAV sidecar for the
virus-scan mandate (year-2 polish; document the seam now).

---

## C. Layer 2 — Extraction & knowledge graph

### C1 — pgvector / pgvectorscale is enabled but never used by the linker — P1

**Evidence**
- `infra/init/00-extensions.sql:1-4` enables `vector` + `vectorscale` +
  `pg_trgm`. `docs/architecture.md` §3.1 lists postgres as
  "Relational store + `vector` + `vectorscale` extensions".
- `services/graph/src/fany_graph/linker/graph.py:140`
  (`_retrieve_candidates`): retrieval is an **in-process O(n²) cosine
  similarity loop** over the run's candidate embeddings
  (`embeddings: dict[ulid, list[float]]` in `LinkerState`). There is no
  pgvector ANN index, no `embedding` table, no `Store` for embeddings.

**What's wrong**
The PRD Layer 2 mandate is "pgvectorscale handles retrieval" (PRD L1 table
+ L2 "What not to build: a custom embedding model. ... pgvectorscale handles
retrieval. The IP is in the graph structure and linking logic, not the
embeddings."). The current implementation retrieves from a per-run
in-memory dict, which works for a 4-document Wirecard fixture but is
O(deal_docs²) and unretrievable across deals — so the *adjustment dataset*
moat (PRD Moat 1: "After 200 deals ... proprietary training dataset") has
no shared vector store to accumulate into.

**Fix**
Add an `embeddings` table in `infra/init/` (`ulid` PK, `deal_id`, `node_ulid`,
`embedding vector(384)`, `model_version`, `ts`) with a
`vectorscale` disk-ANN index. Add a `VectorStore` protocol +
`PgvectorVectorStore` / `InMemoryVectorStore` in
`services/graph/src/fany_graph/store/`. The linker's `embed` node writes
to it; `retrieve_candidates` queries it (filtered by `deal_id` for the
in-deal pass, unfiltered for the cross-deal moat path later). Gate the live
backend behind `REQUIRES_INFRA=1`.

### C2 — FalkorDB store is implemented but never tested against live FalkorDB beyond health — P1 (partly closed, verify)

**Evidence**
- Round-2 NEW-GAP-2 listed graph as having no infra-gated test. That is
  **fixed**: `tests/graph/test_falkordb_store.py` exists and is
  `REQUIRES_INFRA`-gated.
- **But** the test was not run for this review (no `docker compose up`), so
  the round-2 "Status: closed" claim is unverified here. The
  `FalkorDBGraphStore` (`services/graph/src/fany_graph/store/base.py:184`)
  uses `apoc.map.mergeList` in `update_node_extra` (line ~216) — FalkorDB
  does **not** ship APOC by default, so that Cypher will throw at runtime.

**What's wrong**
The `update_node_extra` Cypher relies on APOC, which FalkorDB does not have.
The infra-gated test, if it exercises `update_node_extra`, would catch this;
if it only round-trips `write_node`/`get_node`/`query`, the bug ships to
production silently.

**Fix**
Rewrite `update_node_extra` to merge `extra` without APOC — FalkorDB supports
`coalesce(n.extra, {})` and property-level `SET n.extra = $merged` where
`$merged` is computed client-side (read-merge-write inside a transaction, or
a Lua/`EVAL` script). Verify by running `REQUIRES_INFRA=1 uv run pytest
tests/graph/test_falkordb_store.py` against a live FalkorDB container and
confirming `update_node_extra` round-trips the enrichment pass.

### C3 — BGE3 embedder falls back to a hash embedder that has no semantic signal — P2

**Evidence**
- `services/graph/src/fany_graph/linker/embeddings.py:67` (`LocalHashEmbedder`)
  is the fallback when `sentence-transformers` is absent. It is a
  deterministic feature-hashing embedder: same tokens → same vector, but
  **synonyms have zero cosine similarity**.
- `sentence-transformers` is **not** in `pyproject.toml` or
  `services/graph/pyproject.toml` (grep returns nothing), so the default
  dev/CI path always uses the hash fallback. The container's
  `Dockerfile.graph` does `uv sync --package fany-graph` — no extras, so the
  container also runs the hash fallback.

**What's wrong**
The linker's retrieval step (`SIM_THRESHOLD = 0.05`, `graph.py:22`) is tuned
for the hash embedder (any token overlap triggers a candidate). Against real
filings with paraphrased footnotes, the hash embedder will miss most
QUALIFIES/CONTRADICTS edges the PRD's cross-document linker is supposed to
find. The Cohere path (`USE_COHERE_EMBED=1`) is the documented upgrade but
is off by default and unconfigured in `.env.example`.

**Fix**
Make `sentence-transformers` a real dependency of `fany-graph` (or a graph
extra that `Dockerfile.graph` installs). Pre-download the BGE3 weights in
the image build so cold-start is not paid at request time. Tune
`SIM_THRESHOLD` for the BGE3 distribution (typically 0.5–0.7, not 0.05).
Keep the hash fallback only for unit tests, clearly flagged.

### C4 — IFRS normalisation is seeded but coverage is thin outside DE/FR/EN — P2

**Evidence**
- `data/ifrs/mappings.json` (`ifrs_mapping_version: 1.1.0`) adds German +
  English cash-flow/capex/auditor-fee mappings for the Wirecard dataset.
- The PRD Layer 2 calls the IFRS normalisation mapping "months of work and
  significant IP" across "European accounting conventions." The current map
  is enough for the Wirecard demo but the taxonomy
  (`data/ifrs/canonical_taxonomy.json`) + mappings are far short of the
  "comprehensive" bar the PRD sets.

**What's wrong**
This is an **expected** gap (the PRD itself says "Building this
comprehensively is months of work"), not a code bug. But the LLM fallback
(`fany_graph.ifrs.normaliser.IFRSNormaliser._llm`) is the safety net, and it
is wired through `fany_llm.chat_complete("fast_extract", ...)` — so a real
filing with an unmapped label hits the LLM, which is correct. The risk is
*coverage drift*: there is no metric for "what % of reported labels
normalise deterministically vs. via LLM vs. pending_review." Without that
metric the team cannot tell when the mapping is "good enough."

**Fix**
Add a `/ifrs/coverage` endpoint (or a metrics gauge) that reports, over the
last N deals, the deterministic / fuzzy / llm / pending_review split per
jurisdiction. Surface it in the admin panel's LLM-providers view
(`services/admin/src/fany_admin/routes/system.py:106`). This turns "months
of work" into a measurable burn-down.

---

## D. Layer 3 — Accounting analysis agents

### D1 — deer-flow is a from-scratch shim, not the bytedance/deer-flow package — P2 (accepted deviation, re-verify)

**Evidence**
- Round-2 GAP 5 closed this as an "accepted deviation" via
  `docs/adr/0001-deer-flow-in-process-shim.md`. The shim
  (`services/agents/src/fany_agents/harness/deerflow.py`) vendors the
  *contract* (plan/dispatch/collect/finalise) not the package. The
  `deer-flow` compose container is `python:3.12-slim` + `sleep infinity`
  (`infra/docker-compose.yml:108-116`).
- `infra/.env.example:9` still points every `LLM_*_OPENAI_BASE_URL` at
  `http://deer-flow:8000/v1` — a host that returns nothing (the container
  sleeps).

**What's wrong**
The ADR is sound: vendoring the bytedance package would import a
streamlit/CLI research demo with a different state model. **But** the env
default `LLM_*_OPENAI_BASE_URL=http://deer-flow:8000/v1` is now a
*lie* — there is no OpenAI-compatible server at `deer-flow:8000`. A new
operator copying `.env.example` to `.env` and running `make up` + `make e2e`
against live containers would get connection-refused on every LLM call.

**Fix**
Two options: (a) stand up a real OpenAI-compatible proxy at `deer-flow:8000`
(litellm or vLLM pointed at the configured Deepseek/GLM models) so the env
default is honest, or (b) change `.env.example` defaults to a real provider
URL stub (e.g. `https://api.deepseek.com/v1`) with a comment that the
`deer-flow` container is a placeholder for a self-hosted proxy. Recommend
(a) + document the litellm config in `docs/`; it matches the PRD "deer-flow
harness" intent better than pointing at a sleeping container.

### D2 — LLM routing strategy does not match the PRD model table — P1

**Evidence**
- PRD "LLM routing strategy" table:
  - Fast structured extraction → Deepseek 4 flash
  - Complex judgment tasks → Deepseek 4 flash
  - Highest stakes flags → GLM 5.2
  - Fine-tuned model (month 18+) → Unsloth
- `infra/.env.example:10,15,20` ships:
  - `LLM_FAST_EXTRACT_OPENAI_MODEL=fast-extract-model`
  - `LLM_JUDGMENT_OPENAI_MODEL=judgment-model`
  - `LLM_CRITICAL_FLAG_OPENAI_MODEL=critical-flag-model`
- The admin panel hardcodes `"name": "deepseek"` for all three categories
  (`services/admin/src/fany_admin/routes/system.py:115-129`) regardless of
  the configured model.
- No `GLM`, `glm`, `Zhipu`, or `zhipu` reference anywhere in the env or
  routing code (grep returns only the admin display name).

**What's wrong**
The PRD mandates **different models per category** (Deepseek for fast +
judgment, GLM 5.2 for critical flags). The implementation uses placeholder
model names that all point at the same `deer-flow:8000` endpoint and never
configures a separate critical-flag model. The admin UI *claims* all three
are "deepseek / healthy" which is fiction — there is no live health check,
just a hardcoded status string. A PE firm relying on "the highest-stakes
flags use GLM 5.2" (a PRD selling point) would be misled.

**Fix**
(1) Set `.env.example` defaults to the real model names
(`deepseek-chat`, `deepseek-chat`, `glm-4-plus` or whatever the configured
provider exposes) and document the provider base URLs
(`https://api.deepseek.com/v1`, `https://open.bigmodel.cn/api/paas/v4`).
(2) Make the admin `/llm-providers` endpoint **actually probe** the
configured base URL with a 1-token completion and report real latency +
error rate; the contract is already `LLMProvidersResponse`, just wire a
health check behind it. (3) Add a test that asserts the critical_flag
category has a *different* base URL or model than fast_extract when the
PRD-mode flag is on (env `FANY_PRD_LLM_ROUTING=1`).

### D3 — LLM cost tracker exists but is never invoked — P1

**Evidence**
- `packages/fany-obs/src/fany_obs/llm_tracker.py:65` (`LLMCostTracker`)
  persists per-call spend to `llm_spend_log` + exposes a Prometheus gauge
  `fany_llm_spend_dollars_total{category}`.
- `grep -rn "LLMCostTracker\|record_call\|mount_llm_metrics" services
  packages` returns **zero** callsites outside `fany_obs` itself. The router
  (`packages/fany-llm/src/fany_llm/router.py:chat_complete`) does not record
  any spend. `mount_llm_metrics` is exported but never mounted on any app.

**What's wrong**
The PRD's "cost efficiency at scale" + "Unsloth fine-tune is the cost moat
at scale" thesis depends on **measuring** LLM spend per category per deal.
The tracker is built, tested in isolation, and then never wired in. Every
LLM call today is unmeasured. The cost-card settings in
`packages/fany-config/.../settings.py:rate_card` are dead config.

**Fix**
Wire the tracker into `fany_llm.chat_complete`: after the response, read
`response.usage` (prompt/completion tokens), call
`settings.rate_card(category)`, and `tracker.record_call(...)`. Mount
`mount_llm_metrics(app, tracker)` on each service that calls `fany_llm`
(graph, agents, models, ingestion). Add a `LLM_COST_TRACKING_ENABLED`
short-circuit (already in settings) so hermetic tests skip the DB write.
This is the single highest-leverage P1 for the PRD's cost moat.

### D4 — No LLM retry / backoff / rate-limit handling — P2

**Evidence**
- `packages/fany-llm/src/fany_llm/router.py:chat_complete` calls
  `active_client.chat.completions.create(**kwargs)` once and returns. No
  retry on 429/5xx, no exponential backoff, no circuit breaker.
- grep `RateLimit|429|slowapi|backoff|tenacity` across services/packages →
  no hits (except the CSRF-state comment in auth).

**What's wrong**
The PRD's "well-architected: reliable" mandate is unmet on the LLM
boundary. A single 429 from Deepseek kills a specialist run; the harness's
resumability saves the *run* (good) but every retried run re-hits the same
429 with no backoff.

**Fix**
Add `tenacity` (or a hand-rolled retry) to `chat_complete`: retry on 429 +
5xx with exponential backoff + jitter, max 3 attempts, respect
`Retry-After`. Log each attempt to the audit bus. Add a circuit breaker per
category so a sustained outage degrades to the keyword/hash fallback rather
than hanging the run.

### D5 — Specialist LLM calls are bypassed in the hermetic path; the live path is untested — P2

**Evidence**
- `tests/e2e/conftest.py:50` (`judgment_fn`) is a deterministic stub that
  returns `RELATION=...;CONF=...`. The specialists
  (`services/agents/src/fany_agents/specialists/*`) accept a `judgment_fn`
  injection and the e2e suite injects the stub. The production wiring
  (`fany_llm.chat_complete("judgment", ...)`) is never exercised by any
  test.
- The `RELATION=<...>;CONF=<0-1>` prompt contract
  (`services/graph/src/fany_graph/linker/judgment.py:87`) is fragile: a
  real LLM may wrap the answer in prose, breaking `parse_relation`.

**What's wrong**
The hermetic gate proves the *contract* but not the *live LLM behaviour*.
A real Deepseek/GLM call that returns "The relation is CONTRADICTS with
high confidence 0.9" (instead of `RELATION=CONTRADICTS;CONF=0.9`) would
silently fall back to `keyword_verdict` for every pair, defeating the
linker.

**Fix**
Add a `REQUIRES_LLM=1`-gated test that calls `chat_complete("judgment",
...)` against the configured endpoint with a fixed prompt and asserts the
reply parses. Add a prompt-robustness test that feeds 5 paraphrased valid
replies + 3 malformed ones and asserts the parser accepts the former and
falls back cleanly on the latter. Document the exact prompt + few-shot
examples in `docs/agents/revenue.md` (referenced by
`docs/compliance/eu_ai_act.md` but I did not find it — see F2).

---

## E. Layer 4 — Rules engine

### E1 — CFI base rules = 18, not the PRD's "60 to 80" — P2

**Evidence**
- `data/rules/cfi/` has 18 YAML rules (wc -l on the directory).
- PRD Layer 4: "CFI framework ... Provides approximately 60 to 80 base rules
  covering standard adjustments."

**What's wrong**
The PRD's stated starting library is 60–80 rules; the implementation ships
18. The 18 cover the four PRD red-flag categories (good for the demo) but
leave the standard adjustment surface (D&A policy, lease capitalisation,
R&D capitalisation, stock-based comp, restructuring, fair-value, disposal,
integration, one-off, goodwill impairment, off-balance, DSO/DIO/DPO,
factoring, inventory build, milestone billing, channel stuffing,
related-party concentration, auditor change — the 18 file names) without
the depth a real FDD needs (e.g. IFRS 16 lease separation, IFRS 2
equity-settled vs cash-settled, IAS 12 deferred-tax recognition).

**What's right**
The DSL + evaluator + release versioning are solid; adding rules is a
content task, not an architecture change. The feedback loop stages new
versions correctly (`store.py:209`).

**Fix**
Treat this as a tracked content burn-down: open an issue per missing PRD
adjustment family (target ~60 rules by the anchor-client engagement), each
rule a small YAML + a fixture test. Prioritise IFRS 16 (lease
capitalisation) + IFRS 2 (stock comp) + IAS 12 (deferred tax) since the PRD
expense-normalisation agent calls them out explicitly.

### E2 — SEC/ESMA ingestion parses but nothing is ingested — P2

**Evidence**
- `services/rules/src/fany_rules/sec_esma.py` parses SEC comment letters +
  ESMA decisions into `status=draft` candidates with provenance. Tests pass
  (`tests/rules/test_sec_ingest.py`).
- `data/rules/sec/` and `data/rules/esma/` are **empty** (ls returns
  nothing). The PRD says "Parse 500 of these for a practitioner-grade rules
  library." Zero are parsed.

**What's wrong**
The parser is built but never run against the real corpus. This is an
expected year-1 gap (the PRD calls it "months of work"), but there is no
job or script that ingests even a sample. The `arq_worker.py` only runs a
health-check cron; there is no `ingest_sec_corpus` task.

**Fix**
Add an arq task `rules.ingest_sec_batch(filing_ids: list[str])` that calls
`parse_sec_letter` for each EDGAR filing, writes candidates to the store as
`draft`, and records provenance. Add a small seed corpus (5–10 real
comment letters, public domain) under `data/rules/sec/` so the ingestion is
exercisable in CI without a network fetch. Document the 500-letter target as
a tracked content burn-down (same shape as E1).

### E3 — Feedback consumer loop is not wired — P1

**Evidence**
- The bidirectional feedback contract is *fully* built on the producer side:
  `services/audit/src/fany_audit/feedback/pipeline.py` persists feedback +
  publishes `feedback.received` to the Redis stream `fany:feedback`
  (`services/audit/src/fany_audit/bus/consumer.py:61` `RedisFeedbackStream`).
- The **consumer** side is missing. `services/rules/src/fany_rules/runner.py`
  has `RedisFeedbackStream` (a *publisher* subclass) but **no subscriber**:
  grep `xreadgroup|xread|read_group|consumer_loop|FeedbackConsumer` in
  `services/rules` → only the docstring "stream subscriber (which calls back
  into the feedback endpoint)" (line 88) references a subscriber that does
  not exist.
- The audit consumer (`AuditBusConsumer.poll_once`, `consumer.py:140`)
  exists and is wired behind `POST /audit/bus/poll` — but it is a
  **pull endpoint**, not a background loop: grep `lifespan|on_event|startup`
  in `services/audit` → nothing. Nothing calls `poll_once` on a schedule.
- `arq_worker.py` only runs `scheduled_health_check`; it does not poll the
  audit stream or the feedback stream.

**What's wrong**
The PRD Moat 2 ("Every output needs a structured feedback pathway where an
analyst can mark an adjustment as confirmed, rejected, or modified with a
reason") is **half-built**: feedback is *published* but never *consumed*.
The rules engine never stages a new pending rule version from feedback
unless something manually POSTs `/audit/bus/poll` and there is no
feedback-poll endpoint at all. The feedback loop is therefore **closed in
the demo (in-memory `CapturingFeedbackStream`) and open in production
(no subscriber ever drains `fany:feedback`)**. This is the most important P1
on the rules side: the moat's compounding mechanism is silently broken in
production.

**Fix**
(1) Add a `FeedbackConsumer` in `services/rules/src/fany_rules/` that
`xreadgroup`s `fany:feedback`, calls `RulesRunner.record_feedback` (or a
new `stage_pending_version` method that does not re-publish), and `xack`s.
(2) Wire it as an arq task `rules.consume_feedback_loop` that the
`arq-scheduler` runs on a short interval (every 5s), or as a
`lifespan`-started background task in the rules service. (3) Add a
`POST /rules/feedback/poll` endpoint mirroring `/audit/bus/poll` for
operability. (4) Add a `REQUIRES_INFRA=1` test that publishes a
`feedback.received` event, waits, and asserts a new `draft` rule version
appears in the store. (5) Apply the same fix to the audit consumer: wire
`AuditBusConsumer.poll_once` as an arq task or lifespan loop, not just an
HTTP endpoint.

### E4 — Rules engine determinism test exists but no property-based cross-deal test — P2

**Evidence**
- `tests/rules/test_determinism.py` asserts the same input → same output.
- There is no test that the *same rule* applied to two different deals
  produces adjustments whose deltas are independent (a bug where rule state
  leaks between deals would silently double-count).

**What's wrong**
The resumability invariant (no duplicate adjustments) is tested; the
**cross-deal isolation** invariant is not. A regression where the engine
caches a matched node from deal A into deal B would not be caught.

**Fix**
Add a `tests/rules/test_cross_deal_isolation.py` that runs the engine on
two distinct fixtures back-to-back and asserts each produces only its own
adjustments. Cheap, high-value.

---

## F. Layer 5 — Financial models

### F1 — DCF/LBO assumptions are partly hardcoded — P2

**Evidence**
- `services/models/src/fany_models/dcf.py:96` (`_free_cash_flow_base`):
  `tax_rate = 0.25  # EU mid-market blended rate; assumption records it.`
- `dcf.py:99`: `capex = 0.06 * revenue` when not reported;
  `delta_wc = 0.02 * revenue` when not reported. These are documented
  defaults, recorded in the assumptions log — good.
- The Damodaran loader (`damodaran_loader.py`) does fetch real risk-free
  rates + ERP + betas from the public spreadsheets, with a fixture fallback.
  The snapshot at `data/datasets/damodaran/v20260627/` has 3 small CSVs
  (170/153/115 bytes — clearly fixture-scale, not the real Damodaran
  spreadsheets which are megabytes).

**What's wrong**
The Damodaran snapshot in the repo is fixture-scale (the manifest says
`"used_fixtures": true`). The real refresh path
(`damodaran_refresh.refresh_datasets`) hits the public URLs but is never
exercised in CI (the live test `tests/models/test_damodaran_refresh_live.py`
is `REQUIRES_INFRA`-gated and skipped). So the WACC inputs in the demo are
fixture values, not real Damodaran numbers — fine for the demo, but the
PRD's "intellectually defensible" bar requires the real snapshot be
refreshed on the cron.

**Fix**
(1) Run `refresh_datasets` once against the live Damodaran URLs and commit
the real snapshot (or a representative subset) so the demo's WACC is
defensible. (2) Wire the arq refresh job (`arq_refresh` in
`damodaran_refresh.py:100`) into `arq_worker.py`'s cron list (currently
only `scheduled_health_check` is registered). (3) Add a CI check that the
latest snapshot's `manifest.json` has `"used_fixtures": false` before a
release tag is cut.

### F2 — LBO sources/uses balance invariant is tested; IRR sanity is loose — P2

**Evidence**
- `tests/e2e/test_wirecard.py:60` (`test_models_produce_defensible_outputs`)
  asserts `abs(su.total_sources() - su.total_uses()) < 1e-6` and
  `-1.0 < lbo.irr < 1.0`. The IRR bound is ±100% — extremely loose.

**What's wrong**
A 100% IRR range catches only catastrophic bugs (NaN, sign flip). A real
LBO IRR for a mid-market deal is typically −20% to +60%; the test would
pass for an IRR of 95% which is almost always a modelling error.

**Fix**
Tighten the IRR sanity bound to `(-0.5, 0.8)` for the Wirecard fixture (or
assert against a golden IRR with a small tolerance). Add a per-scenario
IRR assertion (base/upside/downside should be monotonic).

---

## G. Audit trail, feedback, Presidio (AGENTS_08)

### G1 — `RunStore` is in-memory only; agent runs do not survive a restart — P1

**Evidence**
- `services/agents/src/fany_agents/harness/state.py:65` (`RunStore`):
  `self._runs: dict[str, RunState] = {}`. The docstring (line 71) says "A
  future iteration can persist this to postgres; the contract is the
  `RunState` dict." That future iteration has not happened.
- The LangGraph checkpointer *is* persisted (Redis/SQLite,
  `checkpointer.py:46`), so the router graph state survives — but the
  `RunState` envelope (the thing `GET /agents/runs/{id}` returns) does not.
  A container restart loses the run list and every run's
  `adjusted_financials` payload.

**What's wrong**
The PRD's "24–72h" SLA + resumability promise depends on `GET /agents/runs/{id}`
returning the run state after a restart. Today, a restart returns 404 for
every run. The audit trail (which references `run_id`) is intact, but the
*result* of the run is gone unless the caller cached it.

**Fix**
Add a `postgres_agent_runs` table (`run_id` PK, `deal_id`, `status`,
`started_at`, `finished_at`, `adjusted_financials JSONB`, `confidence`,
`dispatched`, `failed_agents`) in `infra/init/`. Implement a
`PostgresRunStore` mirroring `PostgresRuleStore` / `PostgresAuditStore`.
Keep `RunStore` (in-memory) as the hermetic default; gate the postgres
backend behind `REQUIRES_INFRA=1` or a `AGENTS_DATABASE_URL` env. The
contract is already a dict (`RunState.to_dict`), so the migration is
mechanical.

### G2 — Audit trail is append-only in memory; the postgres backend is integration-only — P1 (partly closed, verify)

**Evidence**
- `services/audit/src/fany_audit/store/base.py:284` (`PostgresAuditStore`)
  exists and the schema is in `infra/init/audit_schema.sql`. Round-2
  NEW-GAP-2 was closed by `tests/audit/test_postgres_store.py`.
- **But** the test was not run for this review (no live postgres), so the
  round-2 "closed" claim is unverified. The `PostgresAuditStore` methods
  are all `# pragma: no cover - integration only` — meaning if the schema
  drifted from the SQL, no unit test would catch it.

**What's wrong**
The audit trail is the PRD's Moat 3 + EU AI Act Art. 12 evidence. If the
postgres backend has a latent bug (column mismatch, missing index), it
ships to production untested. The integration test exists but is skipped
by default.

**Fix**
Run `REQUIRES_INFRA=1 uv run pytest tests/audit/test_postgres_store.py` as
part of the release gate (not every CI run — too slow — but on the release
branch). Add a `make e2e-infra` target that runs every
`REQUIRES_INFRA=1` test against a fresh `docker compose up` and fails the
release on any error. Document the drift between the in-memory + postgres
backends in `docs/audit/audit_trail_schema.md`.

### G3 — Anonymisation before external LLM calls is gated behind `REQUIRES_AGENTS_08=1` — P2

**Evidence**
- `services/graph/src/fany_graph/linker/judgment.py:54`:
  `if os.environ.get("REQUIRES_AGENTS_08", "0") != "1": return text, True`
  — i.e. by default the linker does **not** anonymise before the LLM
  judgment call. The anonymisation only runs when `REQUIRES_AGENTS_08=1`.
- The PRD Moat 4 + Layer 1 table: "Presidio anonymisation ... before
  external LLM calls."
- `docs/security.md` §Anonymisation: "Microsoft Presidio runs at
  ingestion (AGENTS_01) and before any external LLM call (AGENTS_08)."

**What's wrong**
The doc says "before any external LLM call"; the code says "only when
`REQUIRES_AGENTS_08=1`." The default production posture is therefore
**non-anonymised** text shipped to the LLM provider, which violates the
GDPR default-strict posture the PRD mandates. The `REQUIRES_AGENTS_08`
flag was a test gate, not a production default.

**Fix**
Invert the default: anonymise before every external LLM call *unless*
`FANY_LLM_ANONYMISE=off` is explicitly set. Keep `PRESIDIO_ENABLED=false`
using the mock fixture (so dev stays hermetic) but the mock still redacts
PII patterns. Document the flag in `infra/.env.example` under the
anonymisation section. Add a test that asserts `judgment.anonymise_text`
is called (mock) on every `chat_complete("judgment", ...)` path.

---

## H. Output layer (AGENTS_09)

### H1 — One-page PDF is exactly one page; analysis pack is multi-page — verified

**Evidence**
- `tests/e2e/test_wirecard.py:54` asserts
  `len(PdfReader(io.BytesIO(one)).pages) == 1`. The renderer
  (`services/output/src/fany_output/render/renderer.py`) enforces the
  one-page budget by construction. Good.

No gap here; noted as a verified PRD requirement.

### H2 — Excel export is wired but untested against real Excel clients — P2

**Evidence**
- `services/models/src/fany_models/excel_export.py` produces a 4-sheet
  workbook (Assumptions, DCF, LBO, Scenarios) with openpyxl. The e2e test
  only asserts the response is `application/vnd.openxmlformats...`; it does
  not open the workbook in Excel or assert formula correctness.

**What's wrong**
A VP pulling assumptions into their own model (the PRD's "Excel export
mandatory" rationale) will hit any formula error immediately. The current
test would not catch a broken formula or a missing sheet.

**Fix**
Add a test that opens the exported bytes with `openpyxl.load_workbook`,
asserts the 4 sheets exist, asserts the Assumptions sheet cites the
Damodaran snapshot version (PRD success criterion, already documented in
`excel_export.py:9`), and asserts at least one formula (e.g. the DCF
equity value cell) evaluates to a number matching `DCFResult.equity_value`
within tolerance.

### H3 — "Beautiful, McKinsey-clarity reports" is subjective but the renderer is plain ReportLab — P3

**Evidence**
- The PRD output-design bullet: "beautiful investment-grade,
  mcksiney-clarity reports." The renderer uses ReportLab's default
  Helvetica + a navy/green/amber/red palette (`renderer.py:54-66`). It is
  clean but not "investment-grade beautiful" — no custom typography, no
  brand-system fonts, no chart polish beyond vector bars.

**What's wrong**
This is a design-quality gap, not a correctness gap. The PRD's "beautiful"
is a sales differentiator; the current output is functional but plain.

**Fix**
Out of scope for a code review; flag for a design pass once the
production-readiness P0/P1s are closed. Consider a Brand-Kit system (the
`services/branding/` service already exists for white-label) that lets the
renderer pick a font + palette per org. The `BrandConfig` seam
(`renderer.py:DEFAULT_BRAND`) is the right hook.

---

## I. Portal (AGENTS_10) + platform services

### I1 — Portal BFF + 11 platform services are implemented and tested — verified

**Evidence**
- `services/portal/` (BFF) + `services/{dashboard,settings,admin,auth,
  billing,teams,integrations,branding,notifications}/` all have FastAPI
  apps, `/healthz` + `/readyz`, in-memory + postgres stores, and tests.
- `portal/src/` (React 19 + Vite + Vitest) — 30 tests pass. The shell,
  Workspace, Checklist, GraphExplorer, Simulator, RedFlags, AuditTrail,
  Dashboard, Settings, Admin, Teams, Notifications components exist.
- MFA (TOTP), SSO (SAML/OIDC), Google OAuth, Stripe billing, data-room
  connectors (Datasite/Intralinks/Ansarada/SharePoint/Google Drive),
  webhooks, API keys, white-label branding, custom domains + ACME TLS —
  all implemented as hermetic services with mock + live seams.

No gap here; this is the most complete part of the implementation. The
`docs/review/PLAN_ADDITION_1_REVIEW.md` already audited it in depth and its
one open item (§15 Notification System) is now closed
(`services/notifications/` exists with routes + tests).

### I2 — Inter-service auth is absent in v1 — P2 (documented, but verify the boundary)

**Evidence**
- `docs/security.md` §"Inter-service trust model (v1)": "All services share
  the Docker Compose `fany.internal` bridge network. There is no per-request
  auth or mTLS between services at this stage."

**What's wrong**
This is a **documented** v1 deferral, not an oversight. But the PRD's
"well-architected: secure" mandate + the EU AI Act "cybersecurity" (Art. 15)
item in `docs/compliance/eu_ai_act.md` both point at this. A misconfigured
ingress that exposes `fany.internal` to the office network would let any
internal client call `POST /rules/feedback` or `POST /audit/events` with no
auth, forging audit rows.

**Fix**
For v1, document the network-boundary assumption in `docs/security.md`
explicitly (already done) + add a compose network policy that drops
ingress to every service except `portal` (the only browser-facing one).
For v2, add service-to-service mTLS or a shared JWT (the auth service
already issues JWTs; reuse the `decode_access_token` seam). Track as a P2
for the EU AI Act evidence pack.

---

## J. Infrastructure & ops

### J1 — `deer-flow` container sleeps; LLM endpoint is fictional — P1 (same root as D1)

See D1 + D2. The `deer-flow` container is `python:3.12-slim` + `sleep
infinity`, yet `.env.example` points every `LLM_*_OPENAI_BASE_URL` at it.
This is the single biggest "demo green, prod red" item: copying
`.env.example` to `.env` and running `make up && make e2e` against live
containers fails on the first LLM call.

### J2 — No CI workflow file — P2

**Evidence**
- `find .github` returns nothing. `ls .github` → no such directory. There is
  no GitHub Actions / GitLab CI / CircleCI config.
- `Makefile` has `lint`, `typecheck`, `test`, `e2e` targets but nothing
  runs them on push/PR.

**What's wrong**
The PRD's "well-architected: ops-excellent" mandate implies CI. Today the
green baseline is reproducible only by a human running `make` locally. A
regression can land because nothing automated enforces the gate.

**Fix**
Add `.github/workflows/ci.yml` running `make lint && make typecheck && make
test && cd portal && npm run test && npm run build` on every PR. Add a
nightly `make e2e-infra` job (gated on a self-hosted runner with docker)
that runs the `REQUIRES_INFRA=1` suite. This is high-leverage and cheap.

### J3 — `tool.uv.dev-dependencies` deprecation + pytest-asyncio warning — P3 (carry-over)

**Evidence**
- Round-2 non-blocking observation 1 + 2: `pyproject.toml` still uses
  `[tool.uv] dev-dependencies` (deprecated); `pytest-asyncio` prints the
  `asyncio_default_fixture_loop_scope` warning on every run.

**Status**
Still present (verified by the warnings summary in this review's pytest
run). Non-blocking but noisy.

**Fix**
Migrate to `[dependency-groups] dev = [...]` (already partially done — the
file has both; remove the `[tool.uv]` block). Add
`asyncio_default_fixture_loop_scope = "function"` to
`[tool.pytest.ini_options]`.

---

## K. EU AI Act compliance (PRD Moat 4)

### K1 — Compliance evidence pack is strong but rests on the Presidio + audit-store backends — P1 (depends on B1 + G2)

**Evidence**
- `docs/compliance/eu_ai_act.md` maps every Art. 9–15 obligation to a
  concrete artifact + test. The map is honest: it lists the Presidio
  real-client gap (round-2 NEW-GAP-3, now code-fixed) and the
  test-side-enrichment gap (round-2 NEW-GAP-1, now code-fixed).
- `tests/e2e/test_compliance_pack.py` asserts the pack assembles.

**What's wrong**
The evidence pack is only as strong as its weakest artifact. Today:
- Art. 10 (Data governance) → Presidio, but the Presidio **container** is
  absent (B1) and the default LLM path does not anonymise (G3).
- Art. 12 (Record-keeping) → postgres audit store, which is
  integration-only and unverified in this review (G2).
- Art. 14 (Human oversight) → feedback loop, which is **open in
  production** because the consumer is not wired (E3).

**Fix**
Closing B1, E3, G2, G3 closes the compliance pack's load-bearing gaps.
After that, re-run `tests/e2e/test_compliance_pack.py` against live infra
(`REQUIRES_INFRA=1`) and attach the output to the pack as the
"verified-against-live-infra" evidence tier.

### K2 — "Formal legal opinion is out of scope" is correctly stated but not tracked — P3

The PRD Moat 4: "obtaining a legal opinion that Fany meets EU AI Act
high-risk system requirements." `docs/compliance/eu_ai_act.md` says "a
formal legal opinion is explicitly out of scope (AGENTS_11)." This is the
right engineering posture. The only action: track the legal-opinion
acquisition as a business milestone (outside the codebase) so it is not
forgotten by year-2 when compliance becomes mandatory.

---

## L. Cross-cutting / global

### L1 — Hermetic-by-default posture is consistent but hides prod-red gaps — meta-observation

Every service boots against an in-memory store when its `*_DATABASE_URL` /
provider key is unset. This is **excellent** for dev velocity and CI speed,
and it is the reason 772 tests pass without infra. But it means the
"demo green" signal is weak evidence for "prod green": the gaps in B1, D2,
E3, G1, G2, J1 are all invisible at the hermetic gate.

**Fix (process, not code)**
Add a `make e2e-infra` target that runs the full e2e suite against
`docker compose up` with `REQUIRES_INFRA=1` + a real LLM endpoint + the
Presidio container. Make it the release gate (not the PR gate). Track the
delta between hermetic-green and infra-green as the "prod-readiness
burn-down." Today that burn-down has at least: B1 (Presidio container),
D1/D2 (LLM endpoint), E3 (feedback consumer), G1 (RunStore), G2 (audit
postgres), J1 (LLM endpoint again).

### L2 — `AGENTS_*.md` files (00–19) are the source of truth for per-agent scope — verified

The 20 `AGENTS_*.md` files + `EXEC.md` waves + `PLAN.md` milestones form a
coherent execution contract. Every service maps to an agent; every agent
has a gate. The implementation respects the monorepo layout
(`PLAN.md §2.1`) exactly. This is a strong foundation.

---

## Priority-ordered punch list (for the next agents)

> Each item is a self-contained ticket. File them in the issue tracker if
> one exists; otherwise pick by priority + dependency order.

**P0 — production blockers (do these first)**
- None that break the hermetic M9 gate. The PRD's production promise is
  unmet, but the demo gate is green.

**P1 — prod-readiness gaps (close before any real deal)**
1. **E3** — Wire the feedback consumer loop (rules + audit). The moat's
   compounding mechanism is silently broken in production.
2. **D2 + J1 + D1** — Stand up a real OpenAI-compatible LLM endpoint
   (litellm/vLLM) at `deer-flow:8000` OR fix `.env.example` to point at real
   provider URLs; configure Deepseek (fast/judgment) + GLM (critical_flag)
   per the PRD routing table.
3. **D3** — Wire `LLMCostTracker` into `fany_llm.chat_complete` + mount
   `/metrics/llm` on every LLM-calling service. The cost moat is unmeasured.
4. **B1** — Add the `presidio` container to `docker-compose.yml` + un-skip
   the live Presidio test.
5. **G1** — Implement `PostgresRunStore` so agent runs survive restarts.
6. **G2** — Run + verify the postgres audit-store integration test against
   live infra; add `make e2e-infra` as the release gate.
7. **B2** — Move Docling extraction to the arq queue so upload is async.
8. **C1** — Add the `embeddings` table + pgvector store so retrieval is not
   in-memory per-run (unblocks the cross-deal moat).
9. **C2** — Fix `update_node_extra` to not use APOC; verify against live
   FalkorDB.

**P2 — fidelity / hardening (close before year-2 scale)**
10. **G3** — Invert the anonymise-before-LLM default to on.
11. **E1** — Expand the CFI rule library toward the PRD's 60–80 (IFRS 16,
    IFRS 2, IAS 12 first).
12. **E2** — Wire an arq `ingest_sec_batch` task + seed a small SEC corpus.
13. **C3** — Make `sentence-transformers` a real dep; tune `SIM_THRESHOLD`.
14. **C4** — Add an IFRS coverage metric + admin surface.
15. **F1** — Refresh the real Damodaran snapshot; wire the arq refresh cron.
16. **A1** — Scaffold the portfolio-monitoring schema (year-2 revenue).
17. **A2** — Wire `deal.completed` → credit debit in billing.
18. **D4** — Add LLM retry/backoff/circuit-breaker to `chat_complete`.
19. **D5** — Add `REQUIRES_LLM=1` judgment-robustness tests.
20. **B3** — Promote Docling from extra to required dep (or document the
    degraded fallback clearly).
21. **B4** — Add upload size + MIME guards.
22. **H2** — Assert Excel export opens + formulas evaluate.
23. **I2** — Add compose network policy dropping ingress to internal services.
24. **J2** — Add `.github/workflows/ci.yml`.
25. **E4** — Add cross-deal isolation test.
26. **F2** — Tighten the LBO IRR sanity bound.

**P3 — polish (whenever)**
27. **J3** — Migrate `[tool.uv] dev-dependencies` → `[dependency-groups]`;
    set `asyncio_default_fixture_loop_scope`.
28. **H3** — Design pass on the PDF renderer (brand-kit fonts + palette).
29. **K2** — Track the EU AI Act legal-opinion acquisition as a business
    milestone.
30. **A3** — No action (anchor-client workflow is business-side).

---

## What is genuinely good (so the next agents do not re-litigate it)

- **Architecture fidelity.** The 5-layer PRD stack maps 1:1 to
  `services/{ingestion,graph,rules,agents,models,output}` + the shared
  `packages/{fany-config,fany-llm,fany-obs}`. Contracts
  (`AdjustedFinancials`, `AuditEvent`, `FeedbackRequest`) live in
  `fany-config` and are imported across services with no cycles.
- **Hermetic-by-default posture.** Every service boots in-memory, every
  external dependency (Presidio, Stripe, Google, SAML, data-room providers,
  LLM) has a mock + live seam behind a flag. This is rare and valuable.
- **Resumability.** The LangGraph checkpointer (Redis/SQLite) +
  idempotent `write_edge`/`update_node_extra` + dedupe keys on
  adjustments/flags mean a killed run resumes without double-counting.
  Tested (`tests/extraction/test_chaos_resumability.py`,
  `tests/agents/test_chaos_resumability.py`).
- **Audit trail.** Append-only, versioned, signed-export, provenance
  walker back to source docs. The EU AI Act evidence pack is the strongest
  part of the codebase.
- **Confidence model.** Three-component (agent/rule/data-quality)
  aggregation with per-component weights recorded on the trail. Explained
  in `docs/confidence_model.md` + tested.
- **Wirecard demo.** All four PRD red flags surface hermetically; the
  one-page PDF is exactly one page; the golden snapshot is reproducible.
- **Platform services.** Auth (TOTP/SSO/Google), billing (Stripe),
  teams, integrations (webhooks + 5 data-room providers + API keys),
  branding (custom domains + ACME), notifications — all implemented +
  tested, all behind the BFF. This is well beyond a typical MVP.
- **Type safety.** `mypy --strict` clean on 308 files. `ruff` clean.
  This is a disciplined codebase.

---

## How to re-verify this review

```bash
# Hermetic gate (no infra)
make lint && make typecheck
uv run pytest tests/e2e/test_wirecard.py tests/e2e/test_red_flags.py -v
cd portal && npx vitest run

# Infra gate (needs docker) — the P1 burn-down
docker compose -f infra/docker-compose.yml up -d
REQUIRES_INFRA=1 uv run pytest tests/infra tests/e2e tests/rules \
  tests/ingestion tests/extraction tests/graph tests/audit tests/models \
  tests/output
# Note: B1 (presidio container), D1/J1 (llm endpoint), E3 (feedback consumer)
# will FAIL here today — that is the point of this review.
```

The single source of truth for "done" remains `make e2e` (PLAN §7); it is
green hermetically. The single source of truth for "production-ready" is
`make e2e-infra` (proposed here); it is **red** today on the P1 items
above. Closing the P1 list turns the second gate green.
