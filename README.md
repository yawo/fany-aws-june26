# Fany

> Rules-based adjusted-financials engine for European mid-market private equity.

Fany turns reported financials into **auditable, investment-grade analysis in
24–72 hours** instead of the usual 3–6 weeks of manual financial due diligence
(FDD). The product is not a document extractor or a valuation model — both of
which exist elsewhere — it is the **principled, auditable normalisation of
reported financials into adjusted financials that reflect economic reality
rather than accounting presentation**. That adjusted-financials layer is the gap
no current player has solved.

The reference case is **Wirecard AG 2016–2018**: Fany runs the full stack on the
public filings and surfaces the four red flags human analysts missed or
ignored, with every number defensible back to a source.

---

## Why Fany

| Dimension | Definition |
| :-- | :-- |
| **What it is** | Rules-based adjusted-financials engine for European mid-market PE |
| **Beachhead customer** | VP or Principal at a EUR 500M–3B AUM PE firm in France and Benelux, running 8–15 deals/year with genuine FDD pain |
| **The pitch** | "Give me your data room on Friday. You have adjusted financials, normalised to IFRS, with full audit notes, by Monday morning." |
| **Primary moat** | Four-layer: proprietary adjustment dataset, living rules knowledge base, workflow lock-in via audit trail, EU AI Act compliance by design |
| **Speed** | 24–72h vs. 3–6 weeks manual |
| **Output** | One-page deal signal (60s), analysis pack (20–40 pages), machine-readable audit trail |

The critical sequencing principle: **do not build the DCF before the adjusted
financials engine works cleanly**. A DCF on unadjusted numbers gives false
precision on a false foundation.

---

## Features

### Core pipeline

- **Document ingestion** (Layer 1) — Docling OCR/extraction over
  PDF/Excel/image uploads; AES envelope encryption before the blob lands in
  MinIO; idempotent content-hash registry in Postgres; data-room checklist that
  auto-marks `received` on classification.
- **Financial knowledge graph** (Layer 2) — proprietary financial-entity schema
  in FalkorDB; IFRS normalisation mapping across European accounting conventions
  (FR/DE/EN/IT/ES/NL); cross-document linker (LangGraph) writing
  `QUALIFIES` / `CONTRADICTS` / `EXPLAINS` edges with verbatim quotes + provenance.
- **Rules engine** (Layer 4) — versioned, auditable, immutable rules
  (`(rule_id, rule_version)` is the append-only primary key); CFI base pack
  seeded (18 rules); SEC/ESMA ingestion; frozen Python DSL operator vocabulary
  validated at load time; release lifecycle with rollback.
- **Accounting analysis agents** (Layer 3) — deer-flow in-process orchestration
  + LangGraph router; five specialist agents (revenue, expense, working capital,
  balance sheet, management); resumable runs via LangGraph checkpointer
  (Redis in prod, sqlite in dev/CI); confidence aggregation with explainable
  per-component weights.
- **Financial models** (Layer 5) — DCF + LBO populated automatically from
  adjusted financials; Damodaran inputs versioned; three scenarios only
  (base/upside/downside), each naming its single driving assumption.
- **Audit trail & feedback** (Layer 2/3) — append-only, versioned JSON audit
  trail (duplicate `ulid` rejected); Presidio anonymisation (GDPR-strict by
  default); practitioner feedback loop that stages new rule versions back into
  AGENTS_04 without touching the active release.
- **Output layer** (Layer 1/2) — ReportLab one-page deal signal (exactly one
  page) + analysis pack with the EBITDA bridge waterfall; footnote-style
  citations on every displayed number; Excel export of the financial model.
- **Client portal** (Layer client) — React 19 + TypeScript + Vite SPA behind a
  thin auth-aware BFF; signed HMAC bearer tokens (OIDC is the documented upgrade
  path); upload, workspace, knowledge-graph explorer, simulator, red-flags,
  audit-trail browser.

### Compliance & audit posture

- **EU AI Act by design** — `docs/compliance/eu_ai_act.md` maps every Art. 9–15
  high-risk-AI obligation to a concrete artifact.
- **Every number is defensible** — each adjustment/flag/model assumption carries
  `source_refs[]` resolvable via `GET /audit/trace/{entity_ulid}` to a document + page.
- **Confidence on every output** — rule weight × data-quality signal, recorded on
  the audit event.
- **Versioned rules** — public rule releases with practitioner feedback feeding
  the next version ("you are on rules engine v1.4, updated last month based on
  23 deal validations").
- **Presidio anonymisation** — mock redactor when `PRESIDIO_ENABLED=false`; real
  Presidio HTTP backend when enabled; re-identification mapping retained.

### Operator experience

- **One-command proof** — `make e2e` runs the full Wirecard pipeline hermetically.
- **Golden snapshot regression** — `tests/e2e/golden/` guards the one-page PDF +
  adjusted-financials JSON baseline; regenerate with `FANY_REGEN_GOLDEN=1`.
- **Strict typing** — `mypy --strict` across every shared package and service.
- **Multi-LLM config** — one OpenAI-compatible endpoint per task category
  (`fast_extract`, `judgment`, `critical_flag`) via `LLM_<CATEGORY>_OPENAI_*` env.

---

## Architecture

Five-layer architecture (PRD §"Build vs partner"). Each layer is owned by one
or two agents (`AGENTS_XX.md` work packages).

| Layer | Decision | Owner |
| :-- | :-- | :-- |
| L1 Ingestion & document management | License & integrate (Docling, encrypted storage, React portal, deer-flow harness, multi-LLM config) | `AGENTS_01` |
| L2 Extraction & knowledge graph | Build & own — financial entity schema (FalkorDB), IFRS normalisation, cross-doc linker (LangGraph) | `AGENTS_02`, `AGENTS_03` |
| L3 Accounting analysis agents | Build & own — deer-flow harness + LangGraph; 5 specialist agents; LLM routing | `AGENTS_05`, `AGENTS_06` |
| L4 Rules engine | Build & own — CFI base rules, SEC/ESMA, practitioner feedback loop, Python DSL | `AGENTS_04` |
| L5 Financial models | Build thin on licensed data — DCF, LBO, Damodaran inputs | `AGENTS_07` |

Cross-cutting services: audit trail + Presidio + feedback (`AGENTS_08`), output
layer (`AGENTS_09`), client portal + BFF (`AGENTS_10`), Wirecard demo + EU AI Act
compliance (`AGENTS_11`).

**deer-flow note.** PRD/PLAN mandate deer-flow
(`https://github.com/bytedance/deer-flow`) as the agent layer. The repository is
a research demo with a different state model + a streamlit/CLI entrypoint, so
Fany vendors the **contract** of deer-flow's `plan → dispatch → collect →
aggregate_confidence → finalise` loop as a thin in-process driver rather than the
package itself. This is a signed-off deviation recorded in
`docs/adr/0001-deer-flow-in-process-shim.md`.

See `docs/architecture.md` for the full per-agent slice documentation.

---

## Repository layout

```
fany/
├── infra/                # Docker Compose base infra + dev overrides + Dockerfiles
│   ├── docker-compose.yml
│   ├── docker-compose.dev.yml
│   ├── Dockerfile.*       # one per service
│   ├── init/              # SQL init scripts (extensions, audit + rules schemas)
│   ├── arq_worker.py      # arq scheduler + cron jobs
│   ├── smoke.py           # health/readiness service
│   └── .env.example       # every var consumed by any service/package
├── packages/             # Shared python packages (uv workspace members)
│   ├── fany-config/       # Pydantic settings, ULID, audit envelope, adjusted financials
│   ├── fany-llm/          # OpenAI-compatible multi-LLM router (fast_extract/judgment/critical_flag)
│   └── fany-obs/          # logging, metrics, tracing, LLM cost tracker, health helpers
├── services/             # L1–L5 services (uv workspace members)
│   ├── ingestion/         # L1 — Docling OCR, encryption, upload API, registry
│   ├── graph/              # L2 — FalkorDB schema, IFRS mapping, cross-doc linker
│   ├── rules/              # L4 — rules engine, CFI base, SEC/ESMA, DSL
│   ├── agents/             # L3 — deer-flow harness, LangGraph router, specialists
│   ├── models/             # L5 — DCF, LBO, Damodaran loader, Excel export
│   ├── audit/              # audit trail + feedback pipeline + Presidio
│   ├── output/             # one-page, analysis pack PDF, EBITDA bridge
│   └── portal/             # client portal BFF (FastAPI)
├── portal/               # React + TypeScript client portal (Vite SPA)
├── data/                 # Rules, datasets, fixtures
│   ├── rules/             # CFI base pack (18 rules), sec/, esma/
│   ├── datasets/          # Wirecard 2016-2018, Damodaran fixtures
│   └── ifrs/              # canonical IFRS taxonomy + mappings
├── tests/                # Unit, integration, e2e tests
│   └── e2e/               # M9 gate — Wirecard run + golden snapshot
├── docs/                 # Architecture, security, compliance, demo, ADRs
│   ├── architecture.md
│   ├── adr/               # architecture decision records
│   ├── compliance/        # EU AI Act evidence pack
│   ├── audit/             # audit trail schema, Presidio config
│   ├── agents/            # per-specialist detection catalogues
│   └── api/               # OpenAPI specs
├── AGENTS_00.md … AGENTS_11.md   # self-contained work packages (one per agent)
├── PLAN.md               # master build plan + milestones M1–M9
├── EXEC.md               # wave-based execution strategy
├── PRD.md                # product requirements (five strategy sessions)
├── Makefile             # up/down/test/lint/typecheck/e2e/smoke targets
└── pyproject.toml       # uv workspace root
```

---

## Services & ports

| Service | Container | Port | Layer |
| :-- | :-- | :-- | :-- |
| postgres (pgvector + pgvectorscale) | `fany-postgres` | 5432 | infra |
| falkordb | `fany-falkordb` | 7379 | infra |
| minio | `fany-minio` | 9000 / 9001 (console) | infra |
| redis | `fany-redis` | 6379 | infra |
| arq-scheduler | `fany-arq-scheduler` | — | infra |
| smoke | `fany-smoke` | 8080 | infra |
| deer-flow (placeholder) | `fany-deer-flow` | — | infra |
| ingestion | `fany-ingestion` | 8081 | L1 |
| graph | `fany-graph` | 8082 | L2 |
| rules | `fany-rules` | 8084 | L4 |
| agents | `fany-agents` | 8085 | L3 |
| models | `fany-models` | 8086 | L5 |
| audit | `fany-audit` | 8087 | L2/3 |
| output | `fany-output` | 8088 | L1/2 |
| portal (BFF) | `fany-portal` | 8089 | client |

---

## Quick start

```bash
cp infra/.env.example .env          # then fill in LLM_* keys
make install                        # uv sync (workspace + dev deps)
make up                             # docker compose up -d
make lint                           # ruff
make typecheck                      # mypy --strict on packages/ + services/
make test                           # pytest (hermetic; skips infra/load-gated)
make e2e                            # the M9 gate — full Wirecard run
```

For a full, step-by-step developer setup (prerequisites, env, LLM provider,
infra, portal, tests, troubleshooting), see **`SETUP.md`**.

---

## The M9 gate

The single source of truth for "done" (`PLAN.md §7`) is the Wirecard end-to-end
run:

```bash
docker compose -f infra/docker-compose.yml up -d --build
make e2e                            # REQUIRES_INFRA=1 uv run pytest tests/e2e -v
```

The gate proves: full pipeline → valid `AdjustedFinancials` → **all four** PRD
red flags surfaced (related-party concentration, revenue-vs-cashflow divergence,
off-balance-sheet exposure, auditor language deviation) → one-page + analysis
pack PDFs → signed audit export JSON → EU AI Act compliance pack.

The hermetic variant runs every service in-process with in-memory backends so the
gate is runnable in CI without `REQUIRES_INFRA=1`. The live-container variant
(`test_wirecard_pipeline_live_containers`) proves the docker wiring.

---

## Milestones

| Milestone | Agents done | Gate (what proves it) |
| :-- | :-- | :-- |
| M1 — Platform boot | 00 | `docker compose up` green; LLM router returns a chat completion; `/healthz` 200 |
| M2 — Documents in | 01, 02 | Upload a PDF → encrypted blob + Docling JSON; IFRS mapping resolves a line item |
| M3 — Knowledge graph | 03 | Sample financial statement → entities in FalkorDB; a footnote qualifies a revenue number |
| M4 — Rules + harness | 04, 05 | A rule fires on a fixture producing an adjustment with confidence |
| M5 — Adjusted financials | 06 | Specialists produce the contract from a fixture deal with ≥1 flag each |
| M6 — Models + audit | 07, 08 | DCF/LBO from adjusted financials; every action in audit trail JSON |
| M7 — Outputs | 09 | One-page PDF + EBITDA bridge render; Excel export opens |
| M8 — Portal | 10 | Upload + view one-page + run scenario simulator in browser |
| M9 — Wirecard & compliance | 11 | Full Wirecard run surfaces ≥3 of 4 PRD red flags; EU AI Act evidence pack assembled |

---

## Make targets

| Target | What it does |
| :-- | :-- |
| `make install` | `uv sync` — install workspace + dev deps |
| `make up` / `make up-dev` / `make down` | start / start with hot-reload / stop infra |
| `make build` | build service images |
| `make lint` | `ruff check` on packages + services + tests |
| `make format` | `ruff format` + `ruff check --fix` |
| `make typecheck` | `mypy --strict` on shared packages + every service |
| `make test` | pytest, skipping `integration` + `load` markers |
| `make test-integration` | `REQUIRES_INFRA=1` infra-gated tests |
| `make load-test` | `REQUIRES_LOAD_TEST=1` perf tests |
| `make e2e` | the M9 gate — `REQUIRES_INFRA=1 uv run pytest tests/e2e -v` |
| `make portal-build` / `make portal-test` | build + test the React portal |
| `make smoke` / `graph-smoke` / `agents-smoke` / … | hit live health + sample endpoints |
| `make ps` / `make logs` | container status / tail logs |

---

## Technology choices

| Concern | Choice |
| :-- | :-- |
| Doc extraction / OCR | Docling |
| Vector store | Postgres + pgvectorscale |
| Graph store | FalkorDB |
| Embeddings | BGE3 (local) + Cohere embed-v3 (optional) |
| Agent harness | deer-flow (in-process contract; ADR-0001) |
| Agent graphs | LangGraph |
| Anonymisation | Microsoft Presidio |
| Models | DCF / LBO in Python; Damodaran datasets |
| LLMs | OpenAI-compatible, configurable per category |
| PDF | ReportLab (pure-Python, vector charting) + pypdf |
| Frontend | React 19 + TypeScript + Vite |
| Rules DSL | Python DSL with declarative YAML manifests |
| Python | 3.12+ (workspace pins) |
| Package manager | uv |

---

## Testing

- **Unit** — `make test` (345+ tests, hermetic; in-memory backends).
- **Hermetic E2E** — `uv run pytest tests/e2e` (38 tests; the M9 gate, in-process).
- **Infra-gated** — `REQUIRES_INFRA=1 uv run pytest tests/infra tests/e2e` against
  live containers (compose/arq + the live Wirecard variant).
- **Portal** — `cd portal && npm run test` (Vitest) + `npm run build`.
- **Golden snapshot** — `tests/e2e/golden/`; regenerate with
  `FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py`.

---

## Key docs

- `PRD.md` — product requirements (five strategy sessions, ICP, moat, pricing).
- `PLAN.md` — master build plan, milestones, work-package dependency graph.
- `EXEC.md` — wave-based execution strategy.
- `AGENTS_00.md` … `AGENTS_11.md` — self-contained, testable work packages.
- `docs/architecture.md` — the layered architecture + every agent slice.
- `docs/compliance/eu_ai_act.md` — Art. 9–15 obligation → artifact map.
- `docs/security.md` — secrets management + rotation procedures.
- `docs/adr/0001-deer-flow-in-process-shim.md` — the deer-flow deviation decision.
- `docs/demo/wirecard_demo.md` — the 60-second one-page + drill-down.
- `docs/rules_dsl_decision.md` — the DSL analysis (M4 gate).

---

## Status

Fany is a pre-MVP engineering build. The M9 gate passes hermetically; the
live-container variants are gated by `REQUIRES_INFRA=1`. Post-MVP roadmap
(portfolio monitoring, data-room connectors, Unsloth fine-tuning, billing
integration) is declared in `PLAN.md §8` but not implemented.

For anything sensitive — secrets, real LLM keys, real deal data — never commit.
Everything flows through env vars documented in `infra/.env.example`.

## License

Proprietary. All rights reserved.
