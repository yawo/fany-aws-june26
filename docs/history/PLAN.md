# Fany — Build Plan

> Companion to `PRD.md`. This is the master execution plan that build agents follow.
> Each `AGENTS_XX.md` is a self-contained, testable work package owned by one agent.

## 1. Product recap (from PRD)

Fany is a rules-based adjusted-financials engine for European mid-market PE. It turns
reported financials into auditable, investment-grade analysis in 24–72h instead of 3–6 weeks.

Five-layer architecture (PRD §"Build vs partner" + Layer tables):

| Layer | PRD decision | Category |
| :-- | :-- | :-- |
| L1 Ingestion & document management | License & integrate (Docling, encrypted storage, manual upload, React portal, deer-flow harness, GraphRAG, multi-LLM config) | 3 |
| L2 Extraction & knowledge graph | Build & own — financial entity schema (FalkorDB), IFRS normalisation mapping, cross-document linker (LangGraph) | 1 |
| L3 Accounting analysis agents | Build & own — deer-flow harness + LangGraph; 5 specialist agents; LLM routing | 1 |
| L4 Rules engine | Build & own — CFI base rules, SEC/ESMA, practitioner feedback loop, possible DSL | 1 |
| L5 Financial models | Build thin on licensed data — DCF, LBO, Damodaran inputs | 2 |

Cross-cutting mandates (PRD ***IMPORTANT*** block):
- Docker Compose for everything; host on AWS but cloud-agnostic.
- deer-flow (https://github.com/bytedance/deer-flow) for the AI agent layer.
- Subagents do NOT get dedicated docker containers.
- Minimal, senior-engineer code only — no verbose intern output.
- Right tool per part: Python, Go, Rust, JavaScript.
- Well-architected: reliable, secure, performant, cost-efficient, ops-excellent.
- EU AI Act compliance by design (audit trail, confidence levels, Presidio anonymisation, versioned rules).
- Multi-LLM config via `LLM_XX_OPENAI_BASE_URL`, `LLM_XX_OPENAI_MODEL`, `LLM_XX_OPENAI_API_KEY`.

### 2.0.1 Language strategy (v1 vs future)

**V1 (M1–M9):** All services in Python. JavaScript/TypeScript for React portal (AGENTS_10). This is sufficient for MVP performance requirements.

**Future (year two+, if needed):**
- Go for high-throughput ingestion worker if Python proves insufficient
- Rust for embeddings server or real-time processing pipeline
- Decision to benchmark and switch is post-MVP; schema and contracts are language-agnostic

**Rationale:** PRD mandates "right tool per part" but premature optimization is wasteful. Start with Python, measure, then optimize specific bottlenecks.

## 2. Architecture & shared contracts

### 2.1 Monorepo layout (all agents must respect this)

```
fany/
  infra/
    docker-compose.yml          # base infra: postgres+pgvectorscale, falkordb, minio, deer-flow
    docker-compose.dev.yml      # hot-reload overrides
    .env.example                # all LLM_* and service config
    init/                       # db init, seeders
  packages/
    fany-config/                # shared config loader + env validation (python)
    fany-llm/                   # OpenAI-compatible multi-LLM client factory + router (python)
    fany-obs/                   # logging, metrics, tracing (python)
  services/
    ingestion/                  # L1 — Docling OCR, encryption, upload API, registry (python)
    graph/                      # L2 — FalkorDB schema, IFRS mapping, cross-doc linker (python)
    rules/                      # L4 — rules engine, CFI base, SEC/ESMA ingestion, DSL (python; OCaml DSL opt)
    agents/                     # L3 — deer-flow harness, LangGraph router, specialist agents (python)
    models/                     # L5 — DCF, LBO, Damodaran loader, Excel export (python)
    audit/                      # audit trail + feedback pipeline + Presidio anonymisation (python)
    output/                     # one-page, analysis pack PDF, EBITDA bridge (python)
  portal/                       # React client portal (typescript)
  data/
    rules/                      # CFI rules, parsed SEC comment letters, ESMA
    datasets/                   # Wirecard 2016-2018, Damodaran, fixtures
  tests/
    e2e/                        # cross-service E2E (Wirecard run)
  docs/
```

### 2.2 Shared contracts every agent depends on

- `packages/fany-llm` — single factory: `get_client(task_category: str)` returns an OpenAI-compatible client from `LLM_<CATEGORY>_OPENAI_*` env. Categories: `fast_extract`, `judgment`, `critical_flag`.
- `packages/fany-config` — Pydantic settings, validates required env at boot, fails fast.
- **Canonical IDs**: every financial entity, document, adjustment, flag, and rule has a ULID string id. No service invents its own id scheme.
- **Audit trail envelope** (owned by AGENTS_08, contract in `packages/fany-config`): every state-changing action emits
  `{ulid, ts, actor, action, input_ref, output_ref, rule_version, confidence, source_refs[]}`.
- **Adjusted-financials contract** (owned by AGENTS_05, defined in `packages/fany-config`): the canonical structure L5 and output consume:
  `{reported, adjustments[], adjusted, flags[], confidence, rule_versions[]}`. AGENTS_06 implements the specialist agent logic that produces it.
- gRPC/HTTP not over-engineered; services talk over internal HTTP JSON in dev, behind a shared docker network. RabbitMQ/Redis only if a concrete need appears.
- **Inter-service network**: services trust the internal Docker network (`fany.internal`) by default. No per-request auth between services in the v1 compose. Cloud environments may add mTLS later without touching business logic.
- **Data room coverage map checklist** (AGENTS_01): `POST /documents/{deal_id}/checklist` declares the expected documents (`annual_report`, `interim`, `management_letter`, `audit_opinion`, `covenant_compliance`, `other`). AGENTS_09 renders analysed / missing / requested in the analysis pack. AGENTS_10 UI lets the PE analyst mark documents as requested before upload.

### 2.3 LangGraph scope (clarification)

LangGraph is used in two places only:
1. **AGENTS_03 — Cross-document linker**: the linker graph (`extract → embed → retrieve → classify → write`) is a LangGraph state machine with checkpointing.
2. **AGENTS_05 — Agent dispatch router**: the routing graph (`plan → dispatch → collect → aggregate → finalise`) is a LangGraph graph.

The five **specialist agents** (AGENTS_06) implement a Python `SpecialistAgent` protocol invoked in-process by the deer-flow harness. Individual specialists are *not* required to be LangGraph graphs unless a specific specialist benefits from that structure. This keeps the PRD Layer 3 table intact while preventing over-engineering.

### 2.4 Technology choices (fixed)

| Concern | Choice |
| :-- | :-- |
| Doc extraction / OCR | Docling |
| Vector store | Postgres + pgvectorscale |
| Graph store | FalkorDB |
| Embeddings | BGE3 (local) + Cohere embed-v3 (OpenAI-compatible API) |
| Agent harness | deer-flow |
| Agent graphs | LangGraph |
| Anonymisation | Microsoft Presidio |
| Models | DCF/LBO in Python; market data Damodaran datasets |
| LLMs | OpenAI-compatible, configurable per category |
| Frontend | React + TypeScript |
| DSL (rules, if needed) | OCaml or Python DSL — decision deferred to AGENTS_04 analysis |

## 3. Work-package breakdown & dependency graph

```
AGENTS_00  Foundation (monorepo, compose, config, LLM router, obs)
   │
   ├──> AGENTS_01  L1 Ingestion & storage
   │       │
   │       └──> AGENTS_03  L2 Extraction & cross-document linker
   │               │
   ├──> AGENTS_02  L2 Graph schema & IFRS normalisation
   │               │
   │               ├──> AGENTS_04  L4 Rules engine
   │               │       ↕
   │               │       └── (bidirectional: AGENTS_04 ↔ AGENTS_08 via event bus)
   │               │
   │               └──> AGENTS_05  L3 Agent harness & router (deer-flow + LangGraph)
   │                       │
   │                       ├──> AGENTS_06  L3 Specialist accounting agents
   │                       │       │
   │                       │       └──> AGENTS_07  L5 Financial models
   │                       │
   │                       └──> AGENTS_08  Audit trail & feedback pipeline (also depends on AGENTS_03, AGENTS_04)
   │                               │
   │                               └──> AGENTS_09  Output layer (one-page, analysis pack)
   │                                       │
   │                                       └──> AGENTS_10  Client portal (React)
   │                                               │
   └──────────────────────────────────────────────► AGENTS_11  Wirecard demo & E2E compliance (depends on all)
```

**Bidirectional dependencies (same wave, coordinated design required):**
- `AGENTS_04 ↔ AGENTS_08`: Feedback loop uses event bus. AGENTS_04 exposes `/rules/feedback` endpoint; AGENTS_08 publishes `feedback.received` events that AGENTS_04 subscribes to. No direct HTTP from AGENTS_08 → AGENTS_04.

Parallelism: after AGENTS_00 lands, AGENTS_01 and AGENTS_02 run in parallel. AGENTS_04 and AGENTS_08 must be designed together (bidirectional dependency) before either can complete. After AGENTS_03+AGENTS_04, AGENTS_05 proceeds. AGENTS_07 and AGENTS_08 can run in parallel once AGENTS_06 (for 07) and AGENTS_03/04 (for 08) are ready.

## 4. Agent roster

| File | Owner scope | Layer | Key deliverable |
| :-- | :-- | :-- | :-- |
| `AGENTS_00.md` | Foundation & infra | L0 | Repo, compose, config, LLM router, observability |
| `AGENTS_01.md` | Ingestion & doc mgmt | L1 | Docling OCR, encrypted storage, upload API |
| `AGENTS_02.md` | Graph schema & IFRS mapping | L2 | FalkorDB schema, IFRS canonical mapping |
| `AGENTS_03.md` | Extraction & cross-doc linker | L2 | Entity extraction, LangGraph linker |
| `AGENTS_04.md` | Rules engine | L4 | DSL/interpreter, CFI base, SEC/ESMA, feedback schema |
| `AGENTS_05.md` | Agent harness & router | L3 | deer-flow + LangGraph harness, state, confidence |
| `AGENTS_06.md` | Specialist accounting agents | L3 | 5 specialist agents + adjusted-financials contract |
| `AGENTS_07.md` | Financial models | L5 | DCF, LBO, Damodaran, Excel export |
| `AGENTS_08.md` | Audit trail & feedback | L2/3 | JSON audit trail, Presidio, feedback → rules |
| `AGENTS_09.md` | Output layer | L1/L2 out | One-page + analysis pack PDF, EBITDA bridge |
| `AGENTS_10.md` | Client portal | L1 | React app: upload, workspace, simulator, explorer |
| `AGENTS_11.md` | Wirecard demo & E2E compliance | all | Wirecard dataset, E2E pipeline, EU AI Act posture |

## 5. Sequencing & milestones

| Milestone | Agents done | Gate (what proves it) |
| :-- | :-- | :-- |
| M1 — Platform boot | 00 | `docker compose up` green; LLM router returns a chat completion from config; health endpoints 200 |
| M2 — Documents in | 01, 02 | Upload a PDF → encrypted blob + Docling JSON; FalkorDB schema created; IFRS mapping service resolves a sample line item |
| M3 — Knowledge graph | 03 | Sample financial statement → entities in FalkorDB; a footnote qualifies a revenue number via linker |
| M4 — Rules + harness | 04, 05 | A rule fires on a fixture producing an adjustment with confidence; harness routes a doc to the right agent and aggregates state |
| M5 — Adjusted financials | 06 | Specialist agents produce the adjusted-financials contract from a fixture deal with ≥1 flag each |
| M6 — Models + audit | 07, 08 | DCF/LBO populated from adjusted financials; every action appears in audit trail JSON; feedback writeback updates rule version |
| M7 — Outputs | 09 | One-page PDF + EBITDA bridge waterfall render from a fixture run; Excel export opens |
| M8 — Portal | 10 | Upload + view one-page + run scenario simulator in browser |
| M8.6 — Dashboard | 12 | User sees their deal pipeline, recent analyses, and usage stats |
| M9 — Wirecard & compliance | 11 | Full Wirecard 2016-2018 run end-to-end surfaces ≥3 of the 4 PRD red flags; EU AI Act evidence pack assembled |

## 6. Cross-cutting success criteria (apply to all agents)

- `docker compose up` (with `.env.example` copied to `.env`) brings the agent's service(s) up with exit 0.
- Every service exposes `/healthz` returning 200 and a `/readyz` reflecting dependency readiness.
- Every LLM call goes through `packages/fany-llm` — no direct OpenAI-client instantiation in services.
- No secrets in repo; everything via env; `.env.example` documents every var the agent adds.
- Every public function/module has at least one unit test; services have an integration test against real containers (testcontainers or compose).
- Python code formatted with `ruff`/`black` (whichever repo adopts in AGENTS_00) and type-checked with `mypy --strict` on shared packages.
- No agent introduces a second docker-per-subagent pattern. Subagents run in-process within the deer-flow harness.
- Each agent updates `docs/architecture.md` only for the slices it owns; no full rewrites.

## 7. How to run & verify the whole plan

```bash
cp infra/.env.example .env          # fill LLM_* keys
docker compose -f infra/docker-compose.yml up -d --build
docker compose run --rm agents pytest tests/e2e/test_wirecard.py   # M9 gate
```

The single source of truth for "done" is the M9 gate: a Wirecard run that surfaces the PRD red flags with a full audit trail, rendered one-page + analysis pack, viewable in the portal.

## 8. Post-MVP roadmap (declared, not implemented now)

> Note: the extended milestones below were renumbered by `PLAN_ADDITION_1.md`
> §16 (M10 = Billing & MFA, M11 = Teams & Integrations, M12 = White-label).
> The roadmap rows below keep their original MVP-era labels (M10–M13) for the
> post-MVP items they describe; they do not collide with the extended
> milestone numbers in `PLAN_ADDITION_1.md` §16, which track the in-scope
> delivery (AGENTS_12–19 + §15). Data-room connectors (M11 below) are now
> partially in scope via AGENTS_18; pricing/billing (M13 below) is in scope
> via AGENTS_16.

| Milestone | Scope | Owner | Rationale |
| :-- | :-- | :-- | :-- |
| M10 — Portfolio monitoring | Recurring company-level financial snapshots, covenant tracking, EUR 800/company/month | Future | PRD revenue model year 2; data model must support recurring snapshots from today (AGENTS_12 dashboard renders current state; recurring snapshots are post-MVP) |
| M11 — Data-room connectors | Datasite / Intralinks / Ansarada API integration | Partial (AGENTS_18) / Future | PRD year-two feature; AGENTS_18 ships the connector contract + mock providers |
| M12 — Unsloth fine-tuned model | Training data export pipeline from audit trail; fine-tune on 200+ deal adjustments | Future / AGENTS_04 + AGENTS_08 | PRD "month 18+" cost moat; schema designed today so data is usable later |
| M13 — Pricing/billing integration | Deal tracking for per-deal engagement billing; `deal.status`, `deal.completed_at` fields; usage export from audit trail | In scope (AGENTS_16) | PRD Session 4 pricing models; AGENTS_08 audit trail already logs per-deal metadata — schema supports this extension |

## 9. EU AI Act compliance map

Every high-risk AI system requirement is mapped to an agent that owns the evidence:

| Requirement | Satisfying agent | Artifact |
| :-- | :-- | :-- |
| Transparency & traceability (Art. 13) | AGENTS_08 | Audit trail JSON + `GET /audit/trace/{ulid}` |
| Risk management & quality assurance | AGENTS_04 | Versioned rules engine + deterministic rule evaluation |
| Human oversight (Art. 14) | AGENTS_08 → AGENTS_04 | Feedback pipeline: analyst can reject/modify any adjustment |
| Record-keeping (Art. 12) | AGENTS_08 | Append-only audit event log with schema versioning |
| Accuracy & robustness | AGENTS_06 | Confidence levels on every adjustment/flag; per-agent detection catalogues |
| Data governance | AGENTS_08 | Presidio anonymisation in ingestion + before external LLM calls |
| Accountability | AGENTS_11 | `docs/compliance/eu_ai_act.md` evidence pack assembled |

AGENTS_11 assembles these artifacts into the compliance evidence pack at M9.
