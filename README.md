# Fany

> Rules-based adjusted-financials engine for European mid-market private equity.

Fany turns reported financials into **auditable, investment-grade analysis in
24–72 hours** instead of the usual 3–6 weeks of manual financial due diligence
(FDD). The product is not a document extractor or a valuation model — both of
which exist elsewhere — it is the **principled, auditable normalisation of
reported financials into adjusted financials that reflect economic reality
rather than accounting presentation**. That adjusted-financials layer is the gap
no current player has solved.

The reference case is **Wirecard AG 2017–2018**. `make demo-real` runs the full
stack on the public annual-report PDFs (Docling, OCR where the PDF has no
usable text layer). Current result: reported revenue and EBITDA match the
published statements for both years (4/4), and **1 of the PRD's 4 red flags
fires** (off-balance-sheet exposure), plus DSO deterioration and goodwill
risk. The silent three are explained, with numbers, in
[`docs/demo/wirecard_real_result.md`](docs/demo/wirecard_real_result.md). That
is the honest baseline; the synthetic dataset used by the regression suite is
not evidence of what Fany finds in real filings.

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

### Core analysis pipeline (AGENTS_00–11)

- **Document ingestion** (Layer 1, `AGENTS_01`) — Docling OCR/extraction over
  PDF/Excel/image uploads (**now a required dependency**); AES envelope
  encryption before the blob lands in MinIO; idempotent content-hash registry
  in Postgres; data-room checklist that auto-marks `received` on classification;
  per-deal engagement table (`deals.status`, `completed_at`) ready for billing.
  **NEW: Rate limiting** (10 uploads/min per IP, configurable via
  `INGESTION_RATE_LIMIT_ENABLED` and `INGESTION_RATE_LIMIT_PER_MINUTE`).
  **NEW: Async extraction path** (`ASYNC_EXTRACTION=1`) returns in <2s while
  Docling runs in the background (verified by timing tests).
- **Financial knowledge graph** (Layer 2, `AGENTS_02` + `AGENTS_03`) —
  proprietary financial-entity schema in FalkorDB; IFRS normalisation mapping
  across European accounting conventions (FR/DE/EN/IT/ES/NL); cross-document
  linker (LangGraph) writing `QUALIFIES` / `CONTRADICTS` / `EXPLAINS` edges with
  verbatim quotes + provenance; BGE3 local embeddings (deterministic hash
  fallback) with optional Cohere embed-v3.
- **Accounting analysis agents** (Layer 3, `AGENTS_05` + `AGENTS_06`) — deer-flow
  in-process orchestration + LangGraph router; five specialist agents (revenue,
  expense, working capital, balance sheet, management); resumable runs via
  LangGraph checkpointer (Redis in prod, sqlite in dev/CI); confidence
  aggregation with explainable per-component weights. **NEW: Per-specialist
  timeout** (`SPECIALIST_TIMEOUT_SECONDS`, default 300s) prevents stuck agents
  from hanging the entire run.
- **Rules engine** (Layer 4, `AGENTS_04`) — versioned, auditable, immutable
  rules (`(rule_id, rule_version)` is the append-only primary key); **CFI base
  pack of 75 rules, every one reachable**: `load_pack` refuses a rule whose
  canonicals the IFRS normaliser never emits or whose `extra` keys extraction
  never writes (REVIEW_OPUS_OCT C4); SEC/ESMA ingestion script
  ready for bulk corpus import; frozen Python DSL operator vocabulary validated
  at load time; release lifecycle with rollback.
- **Financial models** (Layer 5, `AGENTS_07`) — DCF + LBO populated
  automatically from adjusted financials; Damodaran inputs versioned + monthly
  refresh cron (wired at `infra/arq_worker.py:121`); three scenarios only
  (base/upside/downside), each naming its single driving assumption. **LBO IRR
  sanity bound tightened** to (-0.5, 0.8) for realistic returns.
- **Audit trail & feedback** (`AGENTS_08`) — append-only, versioned JSON audit
  trail (duplicate `ulid` rejected); Presidio anonymisation (GDPR-strict by
  default); practitioner feedback loop that stages new rule versions back into
  the rules engine without touching the active release; signed audit export
  (`FANY_AUDIT_EXPORT_KEY`).
- **Output layer** (`AGENTS_09`) — ReportLab one-page deal signal (exactly one
  page) + analysis pack with the EBITDA bridge waterfall; footnote-style
  citations on every displayed number; Excel export of the financial model.
- **Client portal + BFF** (`AGENTS_10`) — React 19 + TypeScript + Vite SPA
  behind a thin auth-aware BFF; signed HMAC bearer tokens (OIDC is the
  documented upgrade path); upload, workspace, knowledge-graph explorer,
  simulator, red-flags, audit-trail browser.
- **Wirecard demo & EU AI Act pack** (`AGENTS_11`) — `make demo-real` runs the
  real 2017/2018 PDFs (the M9 gate, result in `docs/demo/wirecard_real_result.md`);
  `tests/e2e/test_wirecard_synthetic.py` is the hand-built regression fixture;
  the compliance evidence pack is in `docs/compliance/eu_ai_act.md`.

### Platform & workspace services (AGENTS_12–19, PLAN_ADDITION_1)

- **User dashboard** (`AGENTS_12`, `services/dashboard`) — a pure aggregation
  service that composes deal pipeline, recent analyses, and usage stats from
  ingestion/agents/audit/output. Owns no database state (optional Redis cache,
  5-min TTL); degrades per-upstream rather than 500ing. Surfaced through
  `/bff/dashboard/{summary,pipeline,recent-analyses,usage}`.
- **Settings & preferences** (`AGENTS_13`, `services/settings`) — per-user
  notification, analysis-default, export-format, and appearance preferences in
  one `user_preferences` row (JSONB sections). UPSERT-merged via
  `PUT /settings/{section}`; consumed by the portal BFF as `/bff/settings`.
- **Admin panel** (`AGENTS_14`, `services/admin`) — admin-only management of
  users, organizations, license tiers, feature flags, audit logs, and system
  status (incl. maintenance mode + LLM-provider view). Every admin action is
  *also* emitted as an `AGENTS_08` `AuditEvent` so the admin + append-only
  trails stay consistent.
- **Auth & RBAC** (`AGENTS_15`, `services/auth`) — email/password (argon2),
  Google OAuth 2.0, JWT access/refresh sessions (HS256 by default; RS256 upgrade
  path), RBAC + org isolation. Issues the principal claim the portal BFF + admin
  service verify against. Hermetic by default (in-memory user + session stores).
- **Billing & MFA** (`AGENTS_16`, `services/billing` + `services/auth` MFA/SSO)
  — Stripe checkout, subscription management, customer portal, invoice history,
  credit allocation, and webhook handling. TOTP MFA (`pyotp`) + AES-256-GCM
  encrypted backup codes; SSO via SAML 2.0 and OIDC. Stripe is hermetic by
  default: a `MockStripeClient` exercises the full webhook/checkout contract
  without a live account.
- **Teams** (`AGENTS_17`, `services/teams`) — team management with
  sub-organizations, team leads, granular permissions, and deal assignment.
  Reads user/org ids through the membership + team rows it owns; hermetic by
  default.
- **Integrations** (`AGENTS_18`, `services/integrations`) — webhook
  notifications (exponential-backoff delivery + delivery history), data-room
  connectors (Datasite, Intralinks, Ansarada, Google Drive, SharePoint + a
  provider interface), and API-key management with usage tracking. Mock
  providers when `FANY_DATAROOM_LIVE != "1"`.
- **White-label / branding** (`AGENTS_19`, `services/branding`) — per-org brand
  configuration (colours, fonts, logos, report footer), custom domains with DNS
  verification + Let's Encrypt ACME TLS provisioning (hermetic short-circuit in
  dev), and Jinja2 email templates. All assets stored in MinIO/S3.
- **Notifications inbox** (`PLAN_ADDITION_1` §15, `services/notifications`) —
  per-user notification inbox + preferences (`notifications` +
  `notification_preferences` tables). The billing service fans
  `billing.payment_failed` + `credit.low` events into `POST /notifications/emit`
  when `NOTIFICATIONS_BASE_URL` is set. Surfaced through
  `/bff/notifications{,/unread-count,/read-all,/{id}/read,/preferences}`.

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
- **GDPR default-strict** — anonymisation is **on by default** (`FANY_LLM_ANONYMISE=on`);
  only disabled when explicitly set to `off`.
- **Cross-deal isolation** — property-based tests verify rules from one deal
  cannot affect another (`tests/rules/test_cross_deal_isolation.py`).
- **Inter-service auth tracking** — v1 network-trust model documented;
  mTLS/JWT auth tracked for EU AI Act compliance in `docs/security.md`.

### Fault tolerance (NEW)

- **LLM circuit-breaker** — Per-category breaker trips after 5 consecutive
  failures (`LLM_CIRCUIT_BREAKER_FAILURE_THRESHOLD`), resets after 60s
  (`LLM_CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS`), fails fast instead of retrying
  on sustained outages. Fully tested (`tests/fany_llm/test_circuit_breaker.py`).
- **LLM retry/backoff** — 3 retries with exponential backoff + jitter for
  transient failures (429, 5xx, connection/timeout). Non-retryable errors (4xx)
  propagate immediately.
- **FalkorDB graceful degradation** — When `REQUIRES_FALKORDB` is unset and
  FalkorDB is unavailable, the system logs a warning and continues with degraded
  functionality (no cross-document edges, statement parsing proceeds).
- **Specialist timeout** — Each specialist wrapped in `asyncio.wait_for` with
  configurable timeout; on timeout, marks as failed and proceeds with partial results.

---

### Operator experience

- **One-command proof** — `make demo-real` runs the real Wirecard PDFs end to
  end; `make e2e` runs the synthetic Wirecard regression suite hermetically.
- **Golden snapshot regression** — `tests/e2e/golden/` guards the one-page PDF +
  adjusted-financials JSON baseline; regenerate with `FANY_REGEN_GOLDEN=1`.
- **Hermetic-by-default services** — every new platform service boots against
  in-memory stores when its `*_DATABASE_URL` is unset, mirroring the
  `AGENTS_08` Presidio mock posture, so the full platform is exercisable
  without a live Postgres/Stripe/ACME/Google account.
- **Schema migrations** — Manual SQL process documented in `docs/architecture.md`;
  Alembic recommended for production (M12+).

**deer-flow note.** PRD/PLAN mandate deer-flow
(`https://github.com/bytedance/deer-flow`) as the agent layer. The repository is
a research demo with a different state model + a streamlit/CLI entrypoint, so
Fany vendors the **contract** of deer-flow's `plan → dispatch → collect →
aggregate_confidence → finalise` loop as a thin in-process driver rather than the
package itself. This is a signed-off deviation recorded in
`docs/adr/0001-deer-flow-in-process-shim.md`. See `docs/llm_routing.md` for full
explanation of the deer-flow placeholder and LLM routing strategy.

---

## Content Tasks (M3, M4)

Two content tasks remain from `docs/history/FULL_REVIEW_3.md`, requiring external data access:

### M3 — SEC Corpus Batch Ingest

**Goal:** Ingest 500 SEC comment letters into `data/rules/sec/` (current: 5 samples).

**How to close:**
```bash
# 1. Ensure EDGAR access (User-Agent header required by SEC)
export EDGAR_USER_AGENT="your-email@example.com"

# 2. Run the ingest script (dry-run first to verify)
python scripts/ingest_sec_corpus.py --dry-run

# 3. Fetch sample batch (e.g., 50 letters to test)
python scripts/ingest_sec_corpus.py --fetch-sample --limit 50

# 4. Full ingest (requires sustained EDGAR access)
python scripts/ingest_sec_corpus.py --fetch-sample --limit 500 --ingest
```

The script (`scripts/ingest_sec_corpus.py`) handles:
- EDGAR rate limiting (10 req/sec)
- HTML → plain text extraction
- Integration with `fany_rules.sec_ingest` pipeline
- Progress logging and resume capability

### M4 — Damodaran Real Data Refresh

**Goal:** Replace fixture Damodaran data with real beta/WACC datasets.

**How to close:**
```bash
# The Damodaran refresh is automated (monthly cron at infra/arq_worker.py:121)
# but requires the spreadsheet files to be available.

# Manual trigger (after Damodaran publishes January update):
# 1. Download from https://pages.stern.nyu.edu/~adamodar/New_Home_Page/data.html
#    - beta.xls
#    - totalbeta.xls
#    - waccdata.xls

# 2. Place in data/datasets/damodaran/v{YYYYMMDD}/

# 3. Update manifest.json with real file sizes and set used_fixtures: false
```

The arq cron runs monthly on the 1st at 02:30 UTC. Real refresh pending
Damodaran's annual January publication cycle.

---

## Key docs

- `PRD.md` — product requirements (five strategy sessions, ICP, moat, pricing).
- `SETUP.md` — local setup, the compose stack, running the app.
- `docs/history/` — the build history: plans (`PLAN*.md`, `EXEC.md`), work
  packages (`AGENTS_00–19.md`) and every review (`FULL_REVIEW_*`, `FABLE_*`,
  `REVIEW_OPUS_OCT.md`).
- `docs/architecture.md` — the layered architecture + every agent slice + schema migrations.
- `docs/llm_routing.md` — **NEW: LLM routing strategy, deer-flow explanation, circuit-breaker docs**.
- `docs/compliance/eu_ai_act.md` — Art. 9–15 obligation → artifact map.
- `docs/security.md` — secrets management, rotation procedures, EU AI Act tracking.
- `docs/portal_auth.md` — signed HMAC bearer tokens + the OIDC upgrade path.
- `docs/billing_mfa.md` — Stripe + TOTP MFA + SSO wiring notes.
- `docs/custom_domains.md` — DNS verification + ACME TLS provisioning.
- `docs/training_data_export.md` — audit-trail → fine-tuning dataset export.
- `docs/adr/0001-deer-flow-in-process-shim.md` — the deer-flow deviation decision.
- `docs/demo/wirecard_demo.md` — the 60-second one-page + drill-down.
- `docs/rules_dsl_decision.md` — the DSL analysis (M4 gate).
- `docs/api/*.yaml` — OpenAPI specs (agents, graph, portal).
- `docs/demo/wirecard_real_result.md` — what Fany finds in the real Wirecard filings.

---

## Repository layout

---

## Repository layout

```
fany/
├── infra/                # Docker Compose stack + the app image
│   ├── docker-compose.yml         # 6 containers: app, worker, postgres, falkordb, minio, redis
│   ├── docker-compose.dev.yml     # source mounts + restart-on-change
│   ├── app_main.py                # every service in ONE process (REVIEW_OPUS_OCT H2)
│   ├── Dockerfile.app             # the app image
│   ├── init/                      # SQL init scripts per service schema
│   ├── arq_worker.py              # arq scheduler + cron jobs
│   ├── smoke.py                   # health/readiness service
│   └── .env.example               # every var consumed by any service/package
├── packages/             # Shared python packages (uv workspace members)
│   ├── fany-config/      # Pydantic settings, ULID, audit envelope, adjusted financials
│   ├── fany-llm/         # OpenAI-compatible multi-LLM router (fast_extract/judgment/critical_flag)
│   └── fany-obs/         # logging, metrics, tracing, LLM cost tracker, health helpers
├── services/             # Analysis + platform services (uv workspace members)
│   ├── ingestion/         # L1 — Docling OCR, encryption, upload API, registry (AGENTS_01)
│   ├── graph/             # L2 — FalkorDB schema, IFRS mapping, cross-doc linker (AGENTS_02/03)
│   ├── rules/             # L4 — rules engine, CFI base, SEC/ESMA, DSL (AGENTS_04)
│   ├── agents/            # L3 — deer-flow harness, LangGraph router, specialists (AGENTS_05/06)
│   ├── models/            # L5 — DCF, LBO, Damodaran loader, Excel export (AGENTS_07)
│   ├── audit/             # audit trail + feedback pipeline + Presidio (AGENTS_08)
│   ├── output/            # one-page, analysis pack PDF, EBITDA bridge (AGENTS_09)
│   ├── portal/            # client portal BFF (FastAPI) (AGENTS_10)
│   ├── dashboard/         # user dashboard aggregation service (AGENTS_12)
│   ├── settings/          # user preferences & settings service (AGENTS_13)
│   ├── admin/             # admin panel service (AGENTS_14)
│   ├── auth/              # auth & RBAC + MFA/SSO (AGENTS_15 + AGENTS_16)
│   ├── billing/           # Stripe billing service (AGENTS_16)
│   └── notifications/     # notification inbox service (PLAN_ADDITION_1 §15)
├── deferred/             # built + tested, NOT deployed (teams, integrations, branding)
├── portal/               # React 19 + TypeScript client portal (Vite SPA)
├── data/                 # Rules, datasets, fixtures
│   ├── rules/             # CFI base pack (75 reachable rules), sec/, esma/
│   ├── datasets/          # Wirecard (real-PDF manifest + synthetic fixture), Damodaran
│   └── ifrs/              # canonical IFRS taxonomy + mappings
├── tests/                # Unit, integration, e2e tests
│   └── e2e/               # synthetic Wirecard regression + golden snapshot
├── docs/                 # Architecture, security, compliance, demo, ADRs
│   ├── architecture.md
│   ├── adr/               # architecture decision records
│   ├── compliance/        # EU AI Act evidence pack
│   ├── audit/             # audit trail schema, Presidio config
│   ├── agents/            # per-specialist detection catalogues
│   └── api/               # OpenAPI specs (agents, graph, portal)
│   └── history/           # plans, work packages and reviews (build history)
├── scripts/demo_real_wirecard.py  # `make demo-real`: the real-PDF M9 gate
├── PRD.md                # product requirements (five strategy sessions)
├── SETUP.md              # setup + running the stack
├── Makefile             # up/down/test/lint/typecheck/e2e/smoke targets
└── pyproject.toml       # uv workspace root
```

---

## Services & ports

| Service | Container | Port | Layer / owner |
| :-- | :-- | :-- | :-- |
| postgres (timescale + pgvector + pgvectorscale) | `fany-postgres` | 5432 | infra |
| falkordb | `fany-falkordb` | 7379 | infra |
| minio | `fany-minio` | 9000 / 9001 (console) | infra |
| redis | `fany-redis` | 6379 | infra |
| arq-scheduler | `fany-arq-scheduler` | — | infra |
| smoke | `fany-smoke` | 8080 | infra |
| deer-flow (placeholder) | `fany-deer-flow` | — | infra |
| ingestion | `fany-ingestion` | 8081 | L1 (AGENTS_01) |
| graph | `fany-graph` | 8082 | L2 (AGENTS_02/03) |
| rules | `fany-rules` | 8084 | L4 (AGENTS_04) |
| agents | `fany-agents` | 8085 | L3 (AGENTS_05/06) |
| models | `fany-models` | 8086 | L5 (AGENTS_07) |
| audit | `fany-audit` | 8087 | AGENTS_08 |
| output | `fany-output` | 8088 | AGENTS_09 |
| portal (BFF) | `fany-portal` | 8089 | AGENTS_10 |
| dashboard | `fany-dashboard` | 8090 | AGENTS_12 |
| settings | `fany-settings` | 8091 | AGENTS_13 |
| admin | `fany-admin` | 8092 | AGENTS_14 |
| auth | `fany-auth` | 8093 | AGENTS_15 + 16 |
| billing | `fany-billing` | 8094 | AGENTS_16 |
| teams | `fany-teams` | 8095 | AGENTS_17 |
| integrations | `fany-integrations` | 8096 | AGENTS_18 |
| branding | `fany-branding` | 8097 | AGENTS_19 |
| notifications | `fany-notifications` | 8098 | PLAN_ADDITION_1 §15 |

---

## Quick start

```bash
cp infra/.env.example .env          # then fill in LLM_* + provider keys you need
make install                        # uv sync (workspace + dev deps)
make up                             # docker compose up -d
make lint                           # ruff
make typecheck                      # mypy --strict on packages/ + services/
make test                           # pytest (hermetic; skips infra/load-gated)
make demo-real                      # the M9 gate — Fany on the real Wirecard PDFs
make e2e                            # synthetic Wirecard regression suite
```

For a full, step-by-step developer setup (prerequisites, env, LLM provider,
Presidio, embeddings, infra, every service, portal, Stripe/Google/SSO,
tests, troubleshooting), see **`SETUP.md`**.

---

## Deploy on GCP (Compute Engine VM + Docker Compose)

> **En bref (FR)** : une seule VM Compute Engine à Paris fait tourner
> toute la stack Fany en Docker Compose, derrière Caddy. Un bloc de
> commandes collé dans Cloud Shell crée la VM ; elle s'installe toute
> seule au premier boot. Cette section couvre le setup complet et la
> connexion à la VM ; le kit détaillé vit dans
> [`infra/gcp-vm/README.md`](infra/gcp-vm/README.md).

### Architecture

```
internet ──80/443──▶ Caddy ──▶ app (BFF + portal SPA, 127.0.0.1:8089)
                                  │
        ┌─────────────┬───────────┼────────────┬──────────────┐
     postgres      redis       minio*      falkordb      worker (arq)
   (timescale)               (S3 blobs)   (graph)     presidio, jaeger
```

- **One VM**: `e2-standard-4` (4 vCPU / 16 GiB) in `europe-west9-a`
  (Paris), Debian 12, 50 GB pd-balanced boot disk, 4 GiB swap (the app
  image build carries Docling/torch).
- **Static external IP**, firewall opens only **80/443** to the
  internet; **SSH only through IAP** (source range
  `35.235.240.0/20`). Data stores publish no ports; the app BFF binds
  `127.0.0.1:8089`, Caddy is the only edge.
- **Stack**: `infra/docker-compose.yml` + `infra/docker-compose.prod.yml`
  + `infra/gcp-vm/docker-compose.gcp.yml` — postgres, redis, minio,
  falkordb, app, worker, presidio (+anonymizer), jaeger, caddy.
  \*MinIO removed its public community images, so the GCP override runs
  the drop-in `pgsty/silo` fork (same command/env/data format).
- **Diligence opt-in on**: all five workstreams
  (`data_room,financial_dd,commercial_dd,lbo_review,spa_review`),
  external research off.
- **Cost (estimate)**: ≈ **€140–180/month** running 24/7 (VM + disk +
  static IP). Stop the VM when idle → a few €/month; the stack
  restarts itself on boot. Single VM = single point of failure:
  pilot-grade, revisit (GKE/Cloud SQL) before client production.

### Prerequisites

- A GCP project with **billing enabled**; your account can create
  Compute Engine resources (Owner/Editor, or Compute Admin + network).
- **Cloud Shell** in that project (console.cloud.google.com → terminal
  icon) — or a local `gcloud` (see "Connect to the VM" below).
- Optional: a domain/subdomain you control for automatic HTTPS.
  Without one, Fany serves plain HTTP on the VM IP — test only, never
  real client data (credentials travel unencrypted).

### Setup from zero (one paste in Cloud Shell)

Edit the first three lines, paste the whole block:

```bash
PROJECT_ID="REPLACE_WITH_YOUR_PROJECT_ID"
DOMAIN=""   # e.g. "app.example.com" for automatic HTTPS, empty = HTTP on IP
ZONE="europe-west9-a"   # Paris

gcloud config set project "$PROJECT_ID"
gcloud services enable compute.googleapis.com

# Static external IP (DNS/bookmarks survive restarts)
gcloud compute addresses create fany-ip --region=europe-west9
IP="$(gcloud compute addresses describe fany-ip --region=europe-west9 --format='value(address)')"
echo "Fany IP: $IP"

# Firewall: web from the internet; SSH only via the IAP tunnel range
gcloud compute firewall-rules create fany-web \
  --allow=tcp:80,tcp:443 --target-tags=fany-web --source-ranges=0.0.0.0/0
gcloud compute firewall-rules create fany-ssh-iap \
  --allow=tcp:22 --target-tags=fany-web --source-ranges=35.235.240.0/20

# The VM — the startup script does everything else on first boot
gcloud compute instances create fany-vm \
  --zone="$ZONE" \
  --machine-type=e2-standard-4 \
  --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=50GB --boot-disk-type=pd-balanced \
  --address="$IP" \
  --tags=fany-web \
  --metadata=fany-domain="$DOMAIN" \
  --metadata-from-file=startup-script=<(curl -fsSL https://raw.githubusercontent.com/yawo/fany-aws-june26/master/infra/gcp-vm/startup-script.sh)

echo "VM created. If DOMAIN is set, point its A record at $IP now."
```

### What the first boot does

`infra/gcp-vm/startup-script.sh` is idempotent and reruns safely on
every boot. On first boot it:

1. Creates 4 GiB swap; installs Docker Engine + compose plugin.
2. Clones this repo (master) to **`/opt/fany`**.
3. Generates **`infra/.env`** from `infra/.env.example` with strong
   random secrets created **on the VM only** (Postgres, MinIO, JWT,
   encryption keys…), `chmod 600`, never printed, never overwritten on
   reboot. Diligence opt-in (all five workstreams) is set here.
4. Writes the Caddyfile (HTTPS if a domain metadata value is set, HTTP
   on the IP otherwise).
5. Builds the portal SPA (node container) and the **app image
   explicitly before `up`** — the worker reuses `fany/app:latest` with
   no build section, and a bare `up --build` races into pulling it
   from Docker Hub (pull access denied) and aborts.
6. Starts the stack, waits for `GET /healthz`, runs **Alembic
   `upgrade head`** inside the app container.
7. Sets a **random admin password** (seeded DB users ship with a
   non-login placeholder hash; the seeded analyst is disabled) and
   writes it to **`/root/fany-admin-password.txt`**.

**Duration, honestly**: the app image is ~10 GB with the Docling/torch
layer; first boot took **~15–30 min** in practice (image pulls +
build), longer if a pull fails and retries. Later boots are minutes.

**Watch progress**:

```bash
# From Cloud Shell / local gcloud — tail the deploy log on the VM:
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap \
  --command='sudo tail -f /var/log/fany-deploy.log'
# …or the VM serial console in the GCP console (Compute Engine → fany-vm
# → Serial port 1), or: gcloud compute instances get-serial-port-output fany-vm --zone=europe-west9-a
```

Done when the log ends with `deploy done` and
`curl -fsS http://$IP/healthz` (or `https://$DOMAIN/healthz`) answers.

### Connect to the VM

**Option A — Cloud Shell** (nothing to install): open Cloud Shell in
the project, then:

```bash
gcloud config set project REPLACE_WITH_YOUR_PROJECT_ID
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
```

**Option B — local `gcloud`**: install the
[Google Cloud CLI](https://cloud.google.com/sdk/docs/install), then:

```bash
gcloud auth login
gcloud config set project REPLACE_WITH_YOUR_PROJECT_ID
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
```

First SSH ever: `gcloud` generates a key pair
(`~/.ssh/google_compute_engine`), asks for a passphrase (empty is
fine), pushes the public key to project SSH metadata and waits for
propagation — a minute or two, once. SSH goes through the IAP tunnel;
there is no public port 22. On the VM you land as your Google user;
use `sudo` for everything Fany (files are root-owned).

**Key paths on the VM**

| Path | What |
| :-- | :-- |
| `/opt/fany` | repo checkout (master) |
| `/opt/fany/infra/.env` | all secrets + config, `chmod 600`, generated on-VM |
| `/var/log/fany-deploy.log` | startup-script log, every boot |
| `/root/fany-admin-password.txt` | generated admin password (delete after first login) |
| `/opt/fany/portal/dist` | built portal SPA served by the app |

**Day-to-day commands** (on the VM):

```bash
cd /opt/fany
# The compose invocation always takes the three files; alias it:
alias fdc='sudo docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml -f infra/gcp-vm/docker-compose.gcp.yml'
fdc ps                      # container status/health
fdc logs -f app worker      # follow app + worker logs
fdc logs --tail=100 caddy   # edge / TLS issues
sudo docker ps -a           # everything, incl. failed containers
df -h /                     # disk (observed ~28G/49G after first deploy)
free -m                     # memory
```

### First login

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap \
  --command='sudo cat /root/fany-admin-password.txt'
```

Open `https://$DOMAIN` (or `http://$IP`), log in as
**`admin@fany.example`** with that password, change it / invite your
real user from the admin panel, then delete the password file on the
VM. Self-registration is off; Stripe stays disabled until configured
in `.env`; Google login needs a domain + OAuth client (see below).

### Configure API keys (LLM + capability slots)

The generated `.env` keeps dummy LLM keys: the app boots and the
diligence panel renders, but real analysis runs return 401 until real
keys are in. Keys go **only** in `/opt/fany/infra/.env` on the VM —
never in git, never in chat:

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
sudo nano /opt/fany/infra/.env
```

```ini
# Generic OpenAI-compatible slots: base_url + model + key per slot,
# any provider (DeepSeek, GLM, OpenRouter, Mistral, local vLLM/Ollama).
# PRIMARY = fast_extract + judgment, SECONDARY = critical_flag.
# Examples: DeepSeek https://api.deepseek.com/v1 + deepseek-chat;
# GLM https://open.bigmodel.cn/api/paas/v4 + glm-4-plus;
# OpenRouter https://openrouter.ai/api/v1 + <vendor/model>.
FANY_LLM_PRIMARY_BASE_URL=https://api.deepseek.com/v1
FANY_LLM_PRIMARY_MODEL=deepseek-chat
FANY_LLM_PRIMARY_API_KEY=<your key>
FANY_LLM_SECONDARY_BASE_URL=https://open.bigmodel.cn/api/paas/v4
FANY_LLM_SECONDARY_MODEL=glm-4-plus
FANY_LLM_SECONDARY_API_KEY=<your key>

# Capability slots (base_url + model + key each; base_url = provider
# root, per-capability route appended in code). Azure AI Foundry
# example; placeholders only — real keys stay in the VM .env:
FANY_EMBEDDING_BASE_URL=https://hotepconseil.services.ai.azure.com
FANY_EMBEDDING_MODEL=text-embedding-3-large
FANY_EMBEDDING_API_KEY=<your-key>
FANY_RERANKING_BASE_URL=https://hotepconseil.services.ai.azure.com
FANY_RERANKING_MODEL=Cohere-rerank-v5-fast
FANY_RERANKING_API_KEY=<your-key>
FANY_DECISION_BASE_URL=https://hotepconseil.services.ai.azure.com
FANY_DECISION_MODEL=Decision-1.1
FANY_DECISION_API_KEY=<your-key>
# Doc-parse replaces the old Mistral OCR backup: only when Docling
# fails/returns near-empty text, page images egress to this slot and
# results are stamped via=cohere_parse_fallback. Enabled by default
# when configured; FANY_DOC_PARSE_FALLBACK=false disables.
FANY_DOC_PARSE_BASE_URL=https://hotepconseil.services.ai.azure.com
FANY_DOC_PARSE_MODEL=Cohere-parse-v5.1
FANY_DOC_PARSE_API_KEY=<your-key>
# Deprecated AZURE_OPENAI_*_ENDPOINT/_MODEL/_API_KEY aliases
# (AZURE_OPENAI_DOCUMENTINTELLIGENCE_* for doc-parse) still work so an
# existing .env needs no edit; canonical FANY_* wins. Migrate by
# renaming ENDPOINT -> BASE_URL (values unchanged).
```

Then restart the services that read settings (rebuild only if code
changed):

```bash
cd /opt/fany
sudo docker compose -f infra/docker-compose.yml \
  -f infra/docker-compose.prod.yml \
  -f infra/gcp-vm/docker-compose.gcp.yml up -d app worker
```

> **Azure/Cohere shapes unverified live**: the embedding, reranking,
> decision and doc-parse routes above are coded defensively from the
> specified wire shapes; probe keys available during development were
> masked/truncated and Azure returned `401 invalid subscription
> key`, so no live request/response pair has been observed yet.
> Verify with real keys (one embedding call, one rerank, one scanned
> PDF through the parse fallback) before relying on them. The
> decision client has no product call site yet.

### Google login (optional)

"Sign in with Google" is implemented (authorization-code flow, signed
expiring `state`, verified-email check) but **disabled until configured**
(blank client id/secret in `.env` → the button returns 503).

> **A domain is required.** Google rejects OAuth redirect URIs on a bare
> IP address and plain `http` (localhost excepted), so Google login
> cannot work on `http://<VM-IP>`. Do "Domain + HTTPS" below first.

1. In [Google Cloud Console](https://console.cloud.google.com) (same
   project): **Google Auth Platform → Branding** — app name, support
   email; **Audience** — External, add yourself under **Test users**
   (while the app is in Testing, only test users can sign in; publish
   later for everyone). Scopes needed are only the defaults
   `openid email profile` (non-sensitive, no verification review).
2. **Google Auth Platform → Clients → Create client → Web application.**
   Authorized JavaScript origins: leave empty (server-side flow).
   Authorized redirect URI, exactly:
   `https://app.example.com/auth/google/callback`
   (your domain; scheme/host/path must match byte-for-byte).
3. Copy the client ID + secret into `/opt/fany/infra/.env` on the VM
   (never git/chat), plus who may be auto-provisioned:

```ini
GOOGLE_CLIENT_ID=<id>.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=<secret>
GOOGLE_REDIRECT_URI=https://app.example.com/auth/google/callback
# Unknown Google accounts are denied (403) unless allowlisted here.
# Existing Fany users can always sign in with Google. Comma-separated.
FANY_GOOGLE_ALLOWED_EMAILS=you@example.com
FANY_GOOGLE_ALLOWED_DOMAINS=
```

4. Restart the app:
   `cd /opt/fany && sudo docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml -f infra/gcp-vm/docker-compose.gcp.yml up -d app`
   (the startup script already sets `GOOGLE_REDIRECT_URI` from the
   `fany-domain` metadata on a fresh `.env`; on an existing VM set it
   yourself as above). Google changes can take a few minutes to apply;
   `redirect_uri_mismatch` means step 2 and `GOOGLE_REDIRECT_URI` differ.

### Domain + HTTPS

1. Point the domain's **A record** at the static IP (`fany-ip`).
2. Set the metadata and restart so the startup script rewrites the
   Caddyfile and Caddy provisions the certificate:

```bash
gcloud compute instances add-metadata fany-vm --zone=europe-west9-a \
  --metadata=fany-domain=app.example.com
gcloud compute instances reset fany-vm --zone=europe-west9-a
```

### Update / redeploy

```bash
gcloud compute ssh fany-vm --zone=europe-west9-a --tunnel-through-iap
cd /opt/fany && sudo git pull --ff-only
sudo bash infra/gcp-vm/startup-script.sh   # idempotent: rebuilds, migrates, keeps .env + volumes
sudo tail -20 /var/log/fany-deploy.log
```

Alternative without SSH: update the instance `startup-script` metadata
to the new script from master, then
`gcloud compute instances reset fany-vm --zone=europe-west9-a`.
`infra/.env` and Docker volumes survive updates and resets; the
initialized marker is only written after health + migrations + admin
password succeed, so a failed boot retries cleanly next time.

### Service account for automation (optional)

For scripted `gcloud`/API access instead of a human login, create a
dedicated service account with least-privilege roles:

```bash
gcloud iam service-accounts create fany-deployer \
  --display-name="Fany deployer"
gcloud projects add-iam-policy-binding REPLACE_WITH_YOUR_PROJECT_ID \
  --member="serviceAccount:fany-deployer@REPLACE_WITH_YOUR_PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/compute.admin"
gcloud projects add-iam-policy-binding REPLACE_WITH_YOUR_PROJECT_ID \
  --member="serviceAccount:fany-deployer@REPLACE_WITH_YOUR_PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/iam.serviceAccountUser"
gcloud iam service-accounts keys create ~/fany-deployer-key.json \
  --iam-account=fany-deployer@REPLACE_WITH_YOUR_PROJECT_ID.iam.gserviceaccount.com
gcloud auth activate-service-account --key-file=~/fany-deployer-key.json
```

Treat the JSON key like a password: `chmod 600`, never commit it,
never paste it in chat, rotate/delete it when unused
(`gcloud iam service-accounts keys list/delete`). Prefer your human
login via Cloud Shell for one-off work.

### Troubleshooting (real incidents, 27–28 Dec 2026)

- **`connection reset` on the IP** → Caddy is not up yet (still
  building) or failed. Check `sudo docker ps -a` and
  `sudo tail -50 /var/log/fany-deploy.log` on the VM before assuming
  the VM is down.
- **`pull access denied for fany/app`** → the worker reuses the app
  image with no build section; build explicitly first
  (`docker compose … build app`, then `up -d`). The kit already does
  this and pins `worker: pull_policy: never`.
- **`quay.io/minio/minio` 401 / Docker Hub 404** → MinIO removed its
  public community images; the GCP override uses `pgsty/silo`.
- **Caddy `Created`, mount error on `Caddyfile` ("not a directory")**
  → a directory was auto-created where the Caddyfile bind-mount
  expects a file. Remove the stray directory, ensure the generated
  Caddyfile exists at the mounted path, rerun the startup script.
- **Disk filling** → images are heavy (app ~10 GB, timescale ~4.4 GB);
  `df -h /`, prune with `sudo docker image prune` (never
  `docker system prune --volumes` — that deletes Fany data).
- **Doc-parse fallback failing** → check the `FANY_DOC_PARSE_*` slot
  (or deprecated alias) and `FANY_DOC_PARSE_FALLBACK`; it fails closed
  and Docling/pypdf keep the run.

### Backup, stop/start, delete

All state lives in Docker volumes on the boot disk. Minimum viable
backup = scheduled disk snapshots:

```bash
gcloud compute resource-policies create snapshot-schedule fany-daily \
  --region=europe-west9 --daily-schedule --start-time=03:00 \
  --max-retention-days=14
gcloud compute disks add-resource-policies fany-vm \
  --zone=europe-west9-a --resource-policies=fany-daily
```

```bash
gcloud compute instances stop fany-vm --zone=europe-west9-a    # idle: disk+IP cost only
gcloud compute instances start fany-vm --zone=europe-west9-a   # stack restarts itself
gcloud compute instances reset fany-vm --zone=europe-west9-a   # reboot / rerun startup script
```

Delete everything (VM disk and all Fany data go with it — snapshot
first if anything matters):

```bash
gcloud compute instances delete fany-vm --zone=europe-west9-a
gcloud compute addresses delete fany-ip --region=europe-west9
gcloud compute firewall-rules delete fany-web fany-ssh-iap
```

### Security notes

- Secrets exist only in `infra/.env` (`chmod 600`) and
  `/root/fany-admin-password.txt` on the VM; losing the disk loses
  them — snapshots cover this. Never commit `.env` or keys.
- HTTP-on-IP mode is test-only; put a domain + HTTPS on it before any
  real document or credential crosses the wire.
- SSH is IAP-only; the only public surface is Caddy on 80/443.
- Cohere parse fallback sends page images to the configured
  `FANY_DOC_PARSE_*` provider when enabled; leave the slot unset (or
  `FANY_DOC_PARSE_FALLBACK=false`) to keep extraction fully local.


---

## The M9 gate

The gate is Fany on the **real** Wirecard 2017 and 2018 annual reports
(REVIEW_OPUS_OCT C6):

```bash
make demo-real    # downloads the public PDFs (SHA-256 pinned), Docling + OCR,
                  # full pipeline, writes docs/demo/wirecard_real_result.md
```

It reports reported revenue/EBITDA against the published statements and
which of the four PRD red flags fire, with page citations. It is published
as it comes out: today 4/4 headline figures match and 1/4 PRD flags fire.

`make e2e` runs the **synthetic** Wirecard regression suite
(`tests/e2e/test_wirecard_synthetic.py`): hand-built Docling-shaped JSON and a
keyword LLM stand-in. It locks pipeline behaviour (bridge invariant, FY2018
EBITDA, golden snapshot); it is not evidence of what Fany finds in real
filings.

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
| M8.5 — Auth & RBAC | 15 | Login with email/password, Google OAuth, roles enforced |
| M8.6 — Dashboard | 12 | User sees deal pipeline, recent analyses, usage stats |
| M8.7 — Settings | 13 | User saves preferences, defaults apply to new analyses |
| M8.8 — Admin Panel | 14 | Admin manages users, credits, views audit logs |
| M9 — Wirecard & compliance | 11 | `make demo-real` on the real PDFs: published figures reproduced, flags reported honestly (today 1/4); EU AI Act evidence pack |
| M-Real — engine correctness | — | REVIEW_OPUS_OCT §6: bridge invariant, real-statement parser, reachable rules, LLM verdicts used, real Wirecard run, monitoring on the engine, one app |
| M10 — Billing & MFA | 16 | Stripe checkout, subscription management, TOTP MFA |
| M11 — Teams & Integrations | 17, 18 | Teams, webhooks, data room connectors, API keys |
| M12 — White-label | 19 | Custom branding, custom domains, email templates |

(M10–M12 are the extended roadmap from `docs/history/PLAN_ADDITION_1.md` §16;
teams, integrations and white-label are built but deferred, see `deferred/`.)

---

## Make targets

| Target | What it does |
| :-- | :-- |
| `make install` | `uv sync` — install workspace + dev deps |
| `make up` / `make up-dev` / `make down` | start / start with hot-reload / stop infra |
| `make build` | build the app image |
| `make lint` | `ruff check` on packages + services + tests |
| `make format` | `ruff format` + `ruff check --fix` |
| `make typecheck` | `mypy --strict` on shared packages + every service (17 services) |
| `make test` | pytest, skipping `integration` + `load` markers |
| `make test-integration` | `REQUIRES_INFRA=1` infra-gated tests |
| `make load-test` | `REQUIRES_LOAD_TEST=1` perf tests |
| `make demo-real` | the M9 gate: the real Wirecard PDFs end to end |
| `make e2e` | synthetic Wirecard regression — `REQUIRES_INFRA=1 uv run pytest tests/e2e -v` |
| `make portal-build` / `make portal-test` | build + test the React portal |
| `make smoke` | the BFF + every in-process service's `/healthz` (inside the app container) |
| `make portal-smoke` | portal BFF `/healthz` + `/bff/auth/token` |
| `make ps` / `make logs` | container status / tail logs |

---

## Technology choices

| Concern | Choice |
| :-- | :-- |
| Doc extraction / OCR | Docling (**now required dependency**) |
| Vector store | Postgres + pgvectorscale |
| Graph store | FalkorDB |
| Embeddings | BGE3 (local, hash fallback) + Cohere embed-v3 (optional) |
| Agent harness | deer-flow (in-process contract; ADR-0001) |
| Agent graphs | LangGraph |
| Anonymisation | Microsoft Presidio (mock by default) |
| Models | DCF / LBO in Python; Damodaran datasets |
| LLMs | OpenAI-compatible, configurable per category |
| PDF | ReportLab (pure-Python, vector charting) + pypdf |
| Frontend | React 19 + TypeScript + Vite 6 |
| Auth | JWT (HS256 dev / RS256 upgrade), argon2, pyotp TOTP, SAML 2.0 + OIDC SSO |
| Billing | Stripe (mock by default) |
| Email templates | Jinja2 |
| TLS (custom domains) | Let's Encrypt ACME (hermetic short-circuit in dev) |
| Rules DSL | Python DSL with declarative YAML manifests |
| Python | 3.12+ (workspace pins) |
| Package manager | uv |

---

## Testing

- **Unit** — `make test` (~700+ tests, hermetic; in-memory backends).
- **Hermetic E2E** — `uv run pytest tests/e2e` (synthetic Wirecard regression, in-process).
- **Real filings** — `make demo-real` (network + Docling; the M9 gate) and
  `tests/extraction/test_real_statement_pages.py` (20 real statement pages,
  BE/NL/DE/FR/EN, ≥98% of cells exact; currently 100%).
- **Infra-gated** — `REQUIRES_INFRA=1 uv run pytest tests/infra tests/e2e` against
  live containers (compose/arq + the live Wirecard variant).
- **Portal** — `cd portal && npm run test` (Vitest) + `npm run build`.
- **Golden snapshot** — `tests/e2e/golden/`; regenerate with
  `FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py`.
- **Per-service** — every service directory has a matching `tests/<service>/`
  suite (auth, billing, teams, integrations, branding, notifications, dashboard,
  settings, admin).

---

## Key docs

- `PRD.md` — product requirements (five strategy sessions, ICP, moat, pricing).
- `docs/history/` — plans, work packages and reviews.
- `docs/architecture.md` — the layered architecture + every agent slice.
- `docs/compliance/eu_ai_act.md` — Art. 9–15 obligation → artifact map.
- `docs/security.md` — secrets management + rotation procedures.
- `docs/portal_auth.md` — signed HMAC bearer tokens + the OIDC upgrade path.
- `docs/billing_mfa.md` — Stripe + TOTP MFA + SSO wiring notes.
- `docs/custom_domains.md` — DNS verification + ACME TLS provisioning.
- `docs/training_data_export.md` — audit-trail → fine-tuning dataset export.
- `docs/adr/0001-deer-flow-in-process-shim.md` — the deer-flow deviation decision.
- `docs/demo/wirecard_demo.md` — the 60-second one-page + drill-down.
- `docs/rules_dsl_decision.md` — the DSL analysis (M4 gate).
- `docs/api/*.yaml` — OpenAPI specs (agents, graph, portal).

---

## Status

**Engine correctness first (REVIEW_OPUS_OCT).** Reported EBITDA is computed
per period (EBIT + D&A or an explicit EBITDA line, never a multi-year sum);
adjusted EBITDA is reported plus the in-scope adjustment deltas, so the bridge
closes by construction; the statement parser reads real filings (periods,
note columns, locale numbers, brackets, scale); all 75 CFI rules are
reachable; every paid LLM verdict changes the flag it grades. On the real
Wirecard PDFs the published revenue and EBITDA are reproduced exactly and 1 of
the 4 PRD red flags fires (`docs/demo/wirecard_real_result.md`). The DCF/LBO
range is withheld from the deal signal (`FANY_SIGNAL_VALUATION=1` shows it),
and portfolio monitoring bills only engine-derived snapshots.

Deployment is one app process (`infra/app_main.py`) plus the data stores: six
containers. Teams, integrations, branding and SAML are deferred.

The platform-services extension (AGENTS_12–19 + the §15 notifications service)
ships as a hermetic baseline: every service boots against in-memory stores when
its `*_DATABASE_URL` is unset, so the full platform is exercisable without a
live Postgres, Stripe, Google, SAML IdP, or Let's Encrypt account.

**Remaining content tasks** (M3, M4 from `docs/history/FULL_REVIEW_3.md`):
- M3: SEC corpus batch ingest (requires EDGAR access)
- M4: Damodaran real data refresh (requires external data)

Post-MVP roadmap (Unsloth fine-tuning) is declared in
`docs/history/PLAN.md §8` but not implemented.

For anything sensitive — secrets, real LLM keys, real deal data — never commit.
Everything flows through env vars documented in `infra/.env.example`.

## License

Proprietary. All rights reserved.
