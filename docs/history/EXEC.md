# Fany — Execution Strategy

> Companion to `PLAN.md`. Defines the order and parallelism for implementing the agent work packages.

## Overview

The build follows a wave-based execution model. Each wave contains agents that can be developed in parallel. Dependencies between waves are strict.

## Execution Waves

### Wave 1: Foundation
**Agent:** AGENTS_00
**Parallel-safe:** No — Everything depends on this.

```
AGENTS_00 (Foundation & Infrastructure)
├── Create monorepo structure (PLAN.md §2.1 layout)
├── docker-compose.yml (postgres+pgvectorscale, falkordb, minio, redis, arq-scheduler)
├── packages/fany-config (Pydantic settings, env validation, Presidio fixture)
├── packages/fany-llm (OpenAI-compatible multi-LLM router)
├── packages/fany-obs (health/ready helpers, logging, LLM cost tracker)
├── docs/security.md (secret rotation procedure)
└── Makefile (up, down, test, lint, typecheck)
```

**Gate (M1):**
- `docker compose up` exits 0
- `packages/fany-llm.chat_complete()` returns a response from mock endpoint
- `/healthz` returns 200

---

### Wave 2: Parallel Tracks
**Agents:** AGENTS_01, AGENTS_02
**Parallel-safe:** Yes — No dependencies between them.

```
Track A                          Track B
────────                         ────────
AGENTS_01                        AGENTS_02
(Ingestion & Document Mgmt)      (Graph Schema & IFRS)
│                                │
├── Docling OCR integration      ├── FalkorDB node/edge schema
├── Encrypted storage (MinIO)    ├── IFRS normalisation service
├── Upload API + document reg    ├── graph.write API
├── deals table (billing-ready)  ├── graph.read API (GET /graph/query)
└── Data room checklist          └── Canonical IFRS taxonomy
```

**Gate (M2):**
- Upload PDF → encrypted blob + Docling JSON
- FalkorDB schema created; IFRS mapping resolves sample line item

---

### Wave 3: Extraction & Linking
**Agent:** AGENTS_03
**Parallel-safe:** No — Depends on AGENTS_01 (Docling JSON) and AGENTS_02 (graph write API).

```
AGENTS_03 (Extraction & Cross-Document Linker)
├── Statement parser (P&L, BS, CF → LineItem nodes)
├── Footnote/disclosure extractor
├── LangGraph linker (extract → embed → retrieve → classify → write)
└── Cross-document edges (QUALIFIES, CONTRADICTS, EXPLAINS)
```

**Gate (M3):**
- Sample financial statement → entities in FalkorDB
- Footnote qualifies revenue number via `QUALIFIES` edge

---

### Wave 4: Rules + Agent Harness
**Agents:** AGENTS_04, AGENTS_05
**Parallel-safe:** Yes — But must coordinate on bidirectional dependency.

```
AGENTS_04                          AGENTS_05
(Rules Engine)                     (Agent Harness & Router)
│                                  │
├── DSL decision (Python vs OCaml) ├── deer-flow integration
├── CFI base rules (≥15 seeded)    ├── LangGraph router
├── SEC/ESMA ingestion             ├── SpecialistAgent protocol
├── Execution engine               ├── Confidence aggregation
├── /rules/feedback endpoint       └── AdjustedFinancials contract
└── Event bus subscription           │
                                   │
        ↕ BIDIRECTIONAL (event bus) ↕
```

**Critical coordination:**
- AGENTS_04 exposes `POST /rules/feedback`
- AGENTS_08 (Wave 6) publishes `feedback.received` to Redis stream
- AGENTS_04 subscribes to stream, calls its own endpoint internally
- **No direct HTTP from AGENTS_08 → AGENTS_04**

**Gate (M4):**
- Rule fires on fixture producing adjustment with confidence
- Harness routes doc to correct specialist stub

---

### Wave 5: Specialist Agents
**Agent:** AGENTS_06
**Parallel-safe:** No — Depends on AGENTS_05 (protocol) and AGENTS_04 (rules).

```
AGENTS_06 (Specialist Accounting Agents)
├── Revenue recognition agent (booking policies, related-party)
├── Expense normalisation agent (one-offs, IFRS 16, R&D)
├── Working capital agent (DSO/DIO/DPO, factoring)
├── Balance sheet quality agent (goodwill, off-balance-sheet)
└── Management integrity agent (narrative vs numbers)
```

**Gate (M5):**
- Each specialist produces `AgentResult` on fixture
- AGENTS_05 aggregates into `AdjustedFinancials`

---

### Wave 6: Models + Audit Trail
**Agents:** AGENTS_07, AGENTS_08
**Parallel-safe:** Yes — Independent after Wave 5.

```
AGENTS_07                          AGENTS_08
(Financial Models)                 (Audit Trail & Feedback)
│                                  │
├── DCF model (~200 lines)         ├── audit_events table (append-only)
├── LBO model (~400 lines)         ├── Audit trail API
├── Damodaran loader + refresh     ├── Presidio anonymisation service
├── Excel export                   ├── Feedback pipeline (event bus)
└── Scenario narratives            └── EU AI Act evidence artifacts
```

**Gate (M6):**
- DCF/LBO populated from adjusted financials
- Every action appears in audit trail JSON

---

### Wave 7: Output Layer
**Agent:** AGENTS_09
**Parallel-safe:** No — Depends on AGENTS_06 (adjusted financials), AGENTS_07 (models), AGENTS_08 (audit).

```
AGENTS_09 (Output Layer)
├── Adjustment log (PDF section)
├── EBITDA bridge waterfall
├── One-page deal signal (PDF)
├── Red flags report (ranked by materiality)
├── DCF + LBO model section
├── Data room coverage map
└── Templates (versioned)
```

**Gate (M7):**
- One-page PDF + analysis pack PDF render from fixture
- EBITDA bridge waterfall displays correctly
- Every number citeable to audit trail

---

### Wave 8: Client Portal
**Agent:** AGENTS_10
**Parallel-safe:** No — Depends on all prior agents.

```
AGENTS_10 (Client Portal)
├── Auth (OIDC or magic-link)
├── Upload UI → AGENTS_01
├── Deal workspace (status, PDFs, Excel)
├── Data room checklist UI
├── Knowledge-graph explorer → AGENTS_02
├── Sensitivity simulator → AGENTS_07
├── Red-flags view with feedback
└── Audit trail browser → AGENTS_08
```

**Gate (M8):**
- Upload → run → PDF visible in browser
- Sensitivity simulator recomputes on assumption change

---

### Wave 8.5: User Dashboard
**Agent:** AGENTS_12
**Parallel-safe:** No — Depends on AGENTS_10 (portal BFF + SPA) and the upstream services it aggregates (AGENTS_01/05/08/09).

```
AGENTS_12 (User Dashboard)
├── Dashboard aggregation service (services/dashboard)
├── /bff/dashboard/* routes on the portal BFF
└── Dashboard SPA component (deal pipeline, recent analyses, usage)
```

**Gate (M8.6):**
- User sees their deal pipeline, recent analyses, and usage stats behind auth

---

### Wave 8.6: Settings, Admin, Auth
**Agents:** AGENTS_13, AGENTS_14, AGENTS_15
**Parallel-safe:** Yes after AGENTS_10 — independent services behind the BFF.

```
AGENTS_13 (Settings)   AGENTS_14 (Admin)   AGENTS_15 (Auth & RBAC)
├── services/settings   ├── services/admin  ├── services/auth
├── /bff/settings/*     ├── /bff/admin/*    ├── /auth/* (IdP)
└── Settings SPA        └── AdminPanel SPA └── JWT verify seam
```

**Gate (M8.7/M8.8/M8.5):**
- User saves preferences; admin manages users/orgs/licenses; email/password + Google OAuth login enforces roles

---

### Wave 8.7: Billing & MFA
**Agent:** AGENTS_16
**Parallel-safe:** No — extends AGENTS_15 (auth) with TOTP MFA + SSO and adds the billing service.

```
AGENTS_16 (Billing & MFA)
├── services/billing (Stripe checkout, subscription, invoice history, credit allocation)
├── /bff/billing/* + /bff/admin/billing/* routes
├── MFA + SSO routes on services/auth
└── BillingSection + SecuritySection SPA
```

**Gate (M10):**
- Stripe checkout + subscription management + TOTP MFA work end-to-end

---

### Wave 8.8: Teams & Integrations
**Agents:** AGENTS_17, AGENTS_18
**Parallel-safe:** Yes after Wave 8.7 — independent services behind the BFF.

```
AGENTS_17 (Teams)             AGENTS_18 (Integrations)
├── services/teams            ├── services/integrations
├── /bff/teams/* routes       ├── /bff/integrations/{webhooks,data-rooms,api-keys}/*
├── Teams SPA + TeamSelector  └── public /api/v1/* (API-key middleware)
└── permission resolver       └── HMAC-signed webhook delivery
```

**Gate (M11):**
- Teams, webhooks, data-room connectors, API keys all work behind auth

---

### Wave 8.9: White-label
**Agent:** AGENTS_19
**Parallel-safe:** No — depends on AGENTS_18 (integrations) for the data-room seam.

```
AGENTS_19 (White-label)
├── services/branding (brand config, custom domains, email templates)
├── /bff/branding{,/domains,/email-templates}/* routes
└── BrandingSection + EmailTemplatesSection SPA
```

**Gate (M12):**
- Custom branding, custom domains (DNS verify + ACME TLS), email templates render

---

### Wave 8.10: Notification System
**Plan ref:** PLAN_ADDITION_1 §15 (cross-cutting M10 concern; not assigned to an AGENTS file).
**Parallel-safe:** Yes after Wave 8.7 — the billing service fans into it; the BFF + SPA are additive.

```
§15 (Notification System)
├── services/notifications (notification_preferences + notifications tables)
├── /bff/notifications{,/unread-count,/read-all,/{id}/read,/preferences}/* routes
├── POST /notifications/emit (admin-gated fan-in; billing NotificationSink uses it)
└── Notifications SPA inbox
```

**Gate (§15):**
- `GET /notifications` returns the principal's inbox; `POST /notifications/{id}/read` + `/read-all` + `GET /notifications/unread-count` work; billing `credit.low` fans into the inbox when `NOTIFICATIONS_BASE_URL` is set

---

### Wave 9: E2E Integration
**Agent:** AGENTS_11
**Parallel-safe:** No — Final validation.

```
AGENTS_11 (Wirecard Demo & E2E Compliance)
├── Wirecard 2016-2018 dataset
├── Full E2E pipeline test
├── PRD red-flag coverage (≥3 of 4)
├── EU AI Act compliance evidence pack
└── Demo script (docs/demo/wirecard_demo.md)
```

**Gate (M9 — PROJECT DONE):**
- `make e2e` passes
- ≥3 of 4 PRD red flags surfaced
- Full audit trail
- Compliance pack assembled

---

## Dependency Graph (Visual)

```
WAVE 1          WAVE 2              WAVE 3          WAVE 4              WAVE 5          WAVE 6              WAVE 7          WAVE 8          WAVE 9
───────         ──────              ──────          ──────              ──────          ──────              ──────          ──────          ──────

AGENTS_00 ──┬──> AGENTS_01 ────────> AGENTS_03 ──┬──> AGENTS_04 ──────────────────────┬──> AGENTS_06 ──┬──> AGENTS_07 ──┬──> AGENTS_09 ──> AGENTS_10 ──> AGENTS_11
            │                                │     │                                  │                │                │
            └──> AGENTS_02 ─────────────────┘     │     ↕ (event bus)                   │                │                │
                                                 │                                  │                │                │
                                                 └──> AGENTS_05 ─────────────────────┘                │                │
                                                                                                        │                │
                                                                                        └──> AGENTS_08 ─┘                │
                                                                                                                         │
                                                                                        ←────────────────────────────────┘
```

---

## Execution Commands

### Start Wave 1 (Foundation)
```bash
/gsd-execute-phase AGENTS_00
```

### Start Wave 2 (Parallel)
```bash
# Terminal 1
/gsd-execute-phase AGENTS_01

# Terminal 2 (parallel)
/gsd-execute-phase AGENTS_02
```

### Start Wave 4 (Parallel with Coordination)
```bash
# Terminal 1
/gsd-execute-phase AGENTS_04

# Terminal 2 (parallel)
/gsd-execute-phase AGENTS_05

# Both must agree on event bus contracts before proceeding
```

### Run E2E Validation
```bash
docker compose up -d
make e2e
# Or: pytest tests/e2e/test_wirecard.py
```

---

## Parallelism Summary Table

| Wave | Agents | Parallel? | Notes |
|------|--------|-----------|-------|
| 1 | AGENTS_00 | No | Root dependency |
| 2 | AGENTS_01, AGENTS_02 | **Yes** | No cross-dependencies |
| 3 | AGENTS_03 | No | Needs 01 + 02 |
| 4 | AGENTS_04, AGENTS_05 | **Yes** | Coordinate on event bus |
| 5 | AGENTS_06 | No | Needs 04 + 05 |
| 6 | AGENTS_07, AGENTS_08 | **Yes** | Independent |
| 7 | AGENTS_09 | No | Needs 06 + 07 + 08 |
| 8 | AGENTS_10 | No | Needs 09 |
| 9 | AGENTS_11 | No | Final gate |

---

## Key Execution Principles

1. **Gate-driven:** Each agent has explicit success criteria. Don't proceed until gate passes.

2. **Contract-first:** Publish contracts in `packages/fany-config` before implementing. Parallel agents depend on contracts.

3. **Event bus for bidirectional:** AGENTS_04 ↔ AGENTS_08 use Redis stream. Never direct HTTP.

4. **Feature flags for integration:** Use `PRESIDIO_ENABLED=false`, `REQUIRES_AGENTS_08=1`, `REQUIRES_CHAOS=1` to gate integration tests.

5. **Single source of truth:** M9 (`tests/e2e/test_wirecard.py`) is the project's definition of done.

---

## Quick Reference

```bash
# Check current status
make lint && make typecheck && make test

# Run specific agent tests
pytest tests/agents/ -v

# Run integration tests (requires infra)
REQUIRES_INFRA=1 pytest tests/integration/ -v

# Run chaos tests
REQUIRES_CHAOS=1 pytest tests/ -k "chaos" -v

# Full E2E
make e2e
```
