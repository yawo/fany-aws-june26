# Fany — Enhancement Roadmap

> **Date:** 2026-06-30
> **Baseline:** FULL_REVIEW_6.md findings, current git state (commit `340cadf`+), PRD.md targets.
> **Scope:** What can be improved beyond the current ~80% PRD completion.

---

## 1. Security Hardening (Critical Path)

These must land before any external-facing deployment.

| # | Enhancement | Current State | Target | Effort |
|:--|:--|:--|:--|:--|
| S1 | Redis-backed rate limiting (multi-instance) | In-memory per-process only | Sliding-window in Redis; per-account + per-IP | 4h |
| S2 | Account lockout (per-account, not just per-IP) | None | Lock after 10 failed attempts per account; unlock via email or admin | 3h |
| S3 | Password complexity + breach-list check | `min_length=8` only | zxcvbn scoring + HaveIBeenPwned k-anonymity check | 3h |
| S4 | Session invalidation on password change | Password updates but sessions persist | `revoke_all_for_user()` on password change/reset | 30m |
| S5 | Email verification on registration | Tokens issued immediately | Verification email required; account inactive until confirmed | 4h |
| S6 | RS256 JWT (asymmetric signing) | HS256 symmetric | RS256 with key rotation; services verify without sharing secrets | 1d |
| S7 | CORS configuration on all services | None configured | Allowlist-based CORS on auth, portal BFF, public-facing APIs | 1h |
| S8 | MFA enable requires password re-confirmation | No re-auth | Require current password before TOTP enrollment | 30m |
| S9 | Auth event audit trail | No auth events emitted to audit bus | Login/failure/password-change/MFA events → audit store | 3h |
| S10 | TOTP replay prevention | `valid_window=1` with no used-code tracking | Track last-used TOTP timestamp per user in Redis | 1h |

---

## 2. Financial Engine (PRD Feature Gaps)

| # | Enhancement | Current State | PRD Requirement | Effort |
|:--|:--|:--|:--|:--|
| F1 | Investment signal endpoint | No endpoint | Three-level signal (Proceed / Caution / Do Not Proceed) surfaced via BFF + frontend widget | 1d |
| F2 | EBITDA bridge waterfall API | PDF-only render | Structured JSON endpoint for React waterfall chart rendering | 1d |
| F3 | Quality-of-earnings rating | Not computed | High/Medium/Low rating derived from confidence scores across specialists | 4h |
| F4 | DCF country/region/sector-aware WACC | Uses global defaults | Forward country_code + sector to Damodaran lookup for DCF (already works for LBO) | 2h |
| F5 | Cohere reranking in retrieval | Embedding-only similarity | Add rerank step after candidate retrieval in graph linker for precision | 4h |
| F6 | BGE-M3 embeddings (1024-dim) | BGE-small-en-v1.5 (384-dim) | Upgrade embedding model for multilingual + higher quality | 1d |
| F7 | Vector store ON by default | Opt-in via `FANY_USE_VECTOR_STORE=1` | Cross-deal accumulation is a core moat; must be default-on | 30m |
| F8 | SEC corpus expansion (500 letters) | 5 sample letters | Automated EDGAR fetch pipeline to reach PRD target | 2d |
| F9 | Damodaran full-sector coverage | 4 sectors | All ~94 Damodaran industry sectors from annual publication | 1d |
| F10 | Billing model alignment (per-deal engagement) | SaaS monthly tiers | EUR 4.5K-38K per deal + annual retainer with credit system per PRD Session 4 | 2-3d |

---

## 3. Infrastructure & Operations

| # | Enhancement | Current State | Target | Effort |
|:--|:--|:--|:--|:--|
| I1 | Container resource limits | None | `deploy.resources.limits` on all 26 services (CPU + memory) | 2h |
| I2 | Log rotation / structured logging driver | Default json-file, no rotation | `logging: driver: json-file` with `max-size` + `max-file` on all containers | 1h |
| I3 | Alembic schema migrations | Manual SQL scripts | Alembic with per-service version directories; `alembic upgrade head` in CI | 2d |
| I4 | `depends_on` completeness | FalkorDB/MinIO missing from dependents | Add health-check-gated depends for all infra services | 1h |
| I5 | Production docker-compose overlay | Partial `docker-compose.prod.yml` | Full prod overlay: TLS termination, resource limits, restart policies, secrets | 1d |
| I6 | Kubernetes manifests (Helm chart) | None | Helm chart for production deployment beyond single-host compose | 3-5d |
| I7 | Backup strategy (Postgres + MinIO) | None documented | pg_dump cron + MinIO versioning/replication; restore runbook | 1d |
| I8 | Secret rotation automation | Manual rotation documented | Automated JWT key rotation with grace period; Vault integration path | 2d |

---

## 4. Observability & Monitoring

| # | Enhancement | Current State | Target | Effort |
|:--|:--|:--|:--|:--|
| O1 | Prometheus metrics export | OTEL env vars set but no collector | Prometheus sidecar or push-gateway; per-service `/metrics` endpoint | 1d |
| O2 | Grafana dashboards | None | Pre-built dashboards: LLM cost/latency, pipeline throughput, error rates, deal funnel | 1-2d |
| O3 | Alerting rules | None | PagerDuty/Slack alerts for: LLM circuit-breaker open, error rate spike, disk usage | 4h |
| O4 | Distributed tracing (Jaeger/Tempo) | OTEL env configured, no backend | Wire up trace collector; propagate trace-id across service calls | 1d |
| O5 | LLM cost dashboard | Cost tracker exists in fany-obs | Aggregate daily/weekly/per-deal LLM spend; alert on budget threshold | 4h |
| O6 | SLA monitoring (pipeline latency) | No measurement | Track ingestion-to-output latency per deal; alert if >72h target breached | 4h |

---

## 5. Developer Experience

| # | Enhancement | Current State | Target | Effort |
|:--|:--|:--|:--|:--|
| D1 | Code coverage gate in CI | `pytest-cov` not installed | 80% minimum coverage; fail CI below threshold | 2h |
| D2 | Integration test CI job (with services) | All `REQUIRES_INFRA` tests skipped | Weekly or on-merge CI job with docker compose up + full test suite | 4h |
| D3 | Load test implementation | Placeholder `pytest.skip()` | Real load test: 50-page PDF within 60s per PRD SLA | 1d |
| D4 | Rate limiter test coverage | `_ENABLED = False` in conftest | Dedicated test that verifies 429 fires after threshold | 1h |
| D5 | Pre-commit hooks (ruff + mypy) | None | Pre-commit config for lint + type-check on staged files | 30m |
| D6 | Dev environment bootstrapping | Multi-step manual setup | `make dev-setup` one-command: uv sync + .env copy + docker up + seed data | 2h |
| D7 | API documentation (Swagger UI) | OpenAPI specs exist in `docs/api/` | Auto-serve Swagger UI on each service `/docs` (FastAPI already does this; ensure enabled) | 1h |
| D8 | Hot-reload for all services in dev | Partial via `docker-compose.dev.yml` | All 17 services hot-reload; portal HMR confirmed working | 2h |

---

## 6. Product Features (Post-MVP / Year 2)

| # | Enhancement | PRD Reference | Description | Effort |
|:--|:--|:--|:--|:--|
| P1 | Portfolio monitoring | PLAN.md M10 | Recurring company-level snapshots, covenant tracking, EUR 800/company/month metered | 2-3w |
| P2 | Data-room auto-sync | PLAN.md M11 / AGENTS_18 | Live Datasite/Intralinks polling; auto-ingest new documents on upload | 1-2w |
| P3 | Unsloth fine-tuning pipeline | PLAN.md M12 | Export audit-trail → SFT dataset; fine-tune on 200+ deal adjustments | 2-3w |
| P4 | Multi-language report generation | PRD beachhead (FR/Benelux) | Generate analysis packs in French/Dutch/German, not just English | 1w |
| P5 | Comparative deal analytics | Not in PRD v1 | Cross-deal benchmarking: "this company's margin profile vs. 30 comparable deals" | 2w |
| P6 | Real-time collaboration | Not in PRD v1 | Multiple analysts annotating the same deal simultaneously (WebSocket) | 3-4w |
| P7 | Mobile-responsive portal | Portal is desktop-only | Responsive layout for tablet/mobile field use at client sites | 1w |
| P8 | Webhook-based pipeline status | Integrations service exists | Push notifications to client systems when analysis completes | 2-3d |
| P9 | Custom rule authoring UI | Rules are YAML-only | In-portal rule editor for practitioner-authored adjustments | 2w |
| P10 | White-label email notifications | Templates exist in branding | Wire notification service → branding templates → actual SMTP delivery | 3-5d |

---

## 7. Quality & Compliance

| # | Enhancement | Current State | Target | Effort |
|:--|:--|:--|:--|:--|
| Q1 | Penetration test | No external audit | Commission pentest on auth + portal + BFF surface | External |
| Q2 | SOC 2 Type II evidence pack | Audit trail exists but not mapped | Map audit events to SOC 2 control objectives; generate evidence report | 1w |
| Q3 | GDPR data export (user right) | Anonymisation exists | `GET /user/data-export` endpoint for full user data portability | 2d |
| Q4 | GDPR data deletion (right to erasure) | No cascade delete | `DELETE /user/account` with cascade across all services | 2-3d |
| Q5 | Accessibility audit (WCAG 2.1 AA) | No audit performed | Axe/Lighthouse audit on portal; fix critical a11y issues | 3-5d |
| Q6 | API versioning strategy | No versioning | URL-prefix versioning (`/v1/`, `/v2/`) with deprecation headers | 1d |
| Q7 | Rate limiting on all public endpoints | Auth-only currently | Extend rate limiting to ingestion upload, model runs, graph queries | 4h |

---

## 8. Priority Recommendation

### Sprint 1 (1 week): Security + P0 fixes
S1, S2, S4, S9, D1, D4, plus the P0/P1 items from FULL_REVIEW_6 (Dockerfiles, MOIC, validate_production calls).

### Sprint 2 (1 week): Financial engine gaps
F1, F2, F3, F4, F7, plus billing model alignment kickoff (F10).

### Sprint 3 (1 week): Infrastructure + observability
I1, I2, I3, I4, O1, O2, O5.

### Sprint 4 (1 week): Polish + DX
D2, D3, D5, D6, S5, S6, Q6.

### Month 2+: Post-MVP features
P1 through P10 in priority order based on client feedback.

---

## Summary

The core financial analysis engine is production-quality. The enhancement surface breaks into:

- **Must-fix security** (10 items, ~2-3 days total) — blocks any deployment
- **PRD feature gaps** (10 items, ~2 weeks) — needed for first client demo
- **Infra/ops maturity** (8 items, ~1.5 weeks) — needed for production
- **Observability** (6 items, ~4 days) — needed to operate confidently
- **DX improvements** (8 items, ~3 days) — accelerates the team
- **Year 2 features** (10 items, ~3 months) — revenue expansion
- **Compliance hardening** (7 items, ~3 weeks) — enterprise sales prerequisite
