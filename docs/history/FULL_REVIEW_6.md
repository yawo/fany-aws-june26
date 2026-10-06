# Fany — Full Comprehensive Review #6 (against PRD.md)

> **Date:** 2026-06-30
> **Scope:** Every service, infrastructure artifact, test, and shared package reviewed against `PRD.md`.
> **Prior reviews:** `FULL_REVIEW_1.md` through `FULL_REVIEW_5.md`.
> **Delta from FULL_REVIEW_5:** Verifies SEC-1/2/3 fixes from commit `340cadf`, performs deeper domain-level review against PRD layers, and identifies new issues.

---

## 0. Verification Baseline

```
Total test functions:        864
Total test files:            ~175
Services:                    17
CFI rules (YAML):            76
Docker compose services:     26
Portal frontend components:  22 .tsx files
Shared packages:             3 (fany-config, fany-llm, fany-obs)
```

---

## 1. FULL_REVIEW_5 Findings — Status Update

### 1.1 P0 Items

| ID | Finding | Status | Evidence |
|:--|:--|:--|:--|
| SEC-1 | Password reset token leaked in API response | ✅ **FIXED** (gated) | `password.py:33` now checks `FANY_ENV == "dev"`. See SEC-1B below for residual risk. |
| SEC-2 | No rate limiting on auth endpoints | ✅ **FIXED** (basic) | `middleware/rate_limit.py` added; applied via `Depends(rate_limit)` on all auth endpoints. See SEC-2B below for production gap. |
| SEC-3 | BFF issues tokens without authentication | ⚠️ **PARTIAL** | `app.py:291` validates via auth service only when `FANY_ENV != "dev"`. Default is still unauthenticated. |

### 1.2 Remaining Items from FULL_REVIEW_5

| ID | Status | Notes |
|:--|:--|:--|
| INFRA-C4 (arq worker build context) | ✅ **FIXED** | `context: ..` now set correctly; COPY paths resolve from project root |
| L5-G2 (run cache rehydration) | ⚠️ STILL BROKEN | Dict → dataclass isinstance failure on restart (see MOD-1 below) |
| L5-G4 (DCF ignores country/region/sector) | ⚠️ PARTIAL | LBO params forwarded; DCF still uses defaults |
| L5-G6 (NullAuditBus on main path) | ⚠️ PARTIAL | Damodaran refresh uses Redis bus; API path still null |
| PS-G1 (portfolio monitoring stub) | ➖ STILL OPEN | Year-2 deferral documented |
| L1-G3, L2-G2, L2-G3, L4-G1, L4-G2, CP-G1, CP-G2 | ➖ STILL OPEN | Unchanged |

---

## 2. NEW Findings — P0 (Deployment Blockers)

### AUTH-P0-1: `validate_production()` is defined but never called

**File:** `services/auth/src/fany_auth/settings.py:111`

The method that blocks startup with default dev secrets (JWT key = `fany-auth-dev-secret-key-min-32-chars-xx`) is never invoked in the startup path. The auth service will boot in production with a well-known signing key. Any attacker who reads the source can forge arbitrary JWT tokens.

**Impact:** Complete authentication bypass in production.
**Fix:** Call `settings.validate_production()` in the lifespan/startup hook.

---

### AUTH-P0-2: Portal `validate_production()` also never called

**File:** `services/portal/src/fany_portal/settings.py:96`

Same pattern. Default auth key `fany-portal-dev-auth-key` is used in production unless `FANY_ENV` is explicitly set AND `validate_production()` is called — neither happens automatically.

**Impact:** BFF token forgery in production.
**Fix:** Same as AUTH-P0-1.

---

### AUTH-P0-3: Rate limiter is in-process memory only

**File:** `services/auth/src/fany_auth/middleware/rate_limit.py:15`

`_hits` is a process-local `defaultdict`. Multi-instance deployment (standard for any production PE platform) means each pod tracks independently. An attacker distributes attempts across instances to bypass rate limiting entirely. Memory also leaks: old IP keys never expire.

**Impact:** Brute-force protection non-existent at scale.
**Fix:** Use Redis-backed rate limiting (the Redis URL is already in settings).

---

## 3. NEW Findings — P1 (High Severity)

### SEC-1B: Token leak defaults to insecure

**File:** `services/auth/src/fany_auth/routes/password.py:33`

`os.environ.get("FANY_ENV", "dev") == "dev"` — defaults to dev when env var is unset. If any deployment omits `FANY_ENV`, the reset token is exposed. Combined with AUTH-P0-1 (validate_production never called), there is no safety net.

**Impact:** Account takeover if FANY_ENV not set.
**Fix:** Default should be `"production"`, not `"dev"`.

---

### SEC-4: Session expiry never validated

**File:** `services/auth/src/fany_auth/services/session_service.py` (validate method)

`validate()` checks only `revoked` status, never compares `expires_at` against current time. Expired sessions remain usable until the JWT itself expires (1h).

**Impact:** Sessions live beyond their intended lifetime.

---

### SEC-5: Password change does not invalidate existing sessions

**File:** `services/auth/src/fany_auth/services/auth_service.py`

`change_password()` and `reset_password()` update the hash but never call `revoke_all_for_user()`. A compromised session remains valid after the user changes their password.

**Impact:** Attacker retains access after breach response.

---

### SEC-6: No account lockout (per-account, not just per-IP)

No per-account lockout exists. Rate limiting is per-IP only. An attacker using rotating IPs (botnets, proxies) can attempt unlimited passwords against a single high-value PE account.

**Impact:** Credential stuffing on targeted accounts.

---

### SEC-7: Google OAuth id_token signature not verified

**File:** `services/auth/src/fany_auth/services/google_oauth.py:167`

`jwt.decode(id_token, options={"verify_signature": False})` — the comment claims verification happens in `_verify_claims` but that method only checks string values (iss, aud), not the cryptographic signature. An attacker can forge tokens.

**Impact:** Google SSO bypass via crafted tokens.

---

### SEC-8: No audit logging for auth events

No auth events (login, failed login, password change, MFA enable/disable) are emitted to the audit bus. For EU AI Act record-keeping and PE compliance (SOC 2, ISO 27001), authentication audit trails are mandatory.

**Impact:** Regulatory non-compliance; breach investigation impossible.

---

### MOD-1: Excel export crashes after service restart

**File:** `services/models/src/fany_models/api/app.py:192-207`

`_RunCache.get_typed()` returns a `dict` (from JSON persistence) after restart, but `export_dcf()` expects `DCFResult` with `.assumptions`, `.scenarios` attributes. Crashes with `AttributeError`.

**Impact:** Excel export broken for any run completed before last restart.
**Fix:** Rehydrate via `DCFResult.model_validate(cached_dict)`.

---

### MOD-2: LBO MOIC formula double-counts exit equity

**File:** `services/models/src/fany_models/lbo.py:391`

`moic = (exit_equity + sum(c for c in equity_cfs[1:])) / equity0` — but `equity_cfs[-1]` already includes `exit_equity` (line 389). MOIC is systematically inflated.

**Impact:** Incorrect financial output shown to PE clients. Trust-destroying for a financial tool.
**Fix:** Remove redundant `exit_equity +` from numerator.

---

### INFRA-1: Dockerfile.models CMD references non-existent module attribute

**File:** `infra/Dockerfile.models:30`

CMD uses `fany_models.api.app:app` but no module-level `app` variable exists — only `create_app()` factory. Container crashes on startup with `AttributeError`. The dev override correctly uses `--factory`.

**Impact:** Models service cannot start in production.
**Fix:** Add `--factory` flag to uvicorn CMD.

---

### INFRA-2: Dockerfile.ingestion uses `--all-packages` with incomplete COPY

**File:** `infra/Dockerfile.ingestion:20`

`uv sync --all-extras --all-packages` requires all 20 workspace members, but only `packages/` and `services/ingestion` are copied. Build fails because it can't find other services.

**Impact:** Ingestion service cannot build.
**Fix:** Change to `uv sync --package fany-ingestion`.

---

## 4. NEW Findings — P2 (Functional Gaps)

### FUNC-1: No investment signal endpoint (PRD Layer 1 "one page")

PRD requires: "Investment signal with visual indicator (Proceed / Proceed with caution / Do not proceed)." No BFF endpoint computes or surfaces this three-level signal. The frontend has no component for it.

---

### FUNC-2: No EBITDA bridge waterfall endpoint

PRD calls this "the single most important visual in the entire output." No structured data endpoint exists for the React frontend to render a waterfall chart. The PDF export may include it, but no API surfaces it.

---

### FUNC-3: No quality-of-earnings rating endpoint

PRD requires "Quality of earnings rating (High / Medium / Low)." Not surfaced by BFF.

---

### FUNC-4: Billing pricing doesn't match PRD model

**File:** `services/billing/src/fany_billing/storage/repository.py:49-95`

Implementation uses SaaS-style monthly tiers (EUR 500/2000/8000/month). PRD specifies per-deal engagement (EUR 4.5K-38K) and annual retainer with deal credits. The conceptual model is different — not just different numbers.

---

### FUNC-5: Portfolio monitoring is a boolean flag, not metered billing

**File:** `services/billing/src/fany_billing/models/subscription.py:28`

PRD requires "EUR 800/company/month" as metered per-company billing. Implementation treats it as a tier feature gate (on/off). No per-company metering exists.

---

### FUNC-6: BGE model version mismatch

**File:** `services/graph/src/fany_graph/linker/embeddings.py:107`

Code uses `BAAI/bge-small-en-v1.5` (an older, smaller model). PRD references "BGE3" which likely means BGE-M3 or the BGE-3 family. 384-dim embeddings vs expected 1024-dim.

---

### FUNC-7: No Cohere reranking in retrieval pipeline

PRD lists "Cohere" in the GraphRAG stack. Embedding path uses Cohere embed-v3, but no reranking step exists in candidate retrieval. Standard GraphRAG pipelines use reranking for precision.

---

### FUNC-8: Vector store accumulation off by default

**File:** `services/graph/src/fany_graph/linker/graph.py`

Cross-deal vector retrieval is behind `FANY_USE_VECTOR_STORE=1` (opt-in). Default config = per-run in-memory only. The PRD's "proprietary adjustment dataset accumulating across every deal" moat requires this to be ON.

---

### FUNC-9: SEC corpus is 5 letters; PRD targets 500

**Location:** `data/rules/sec/` (5 files)

The parser/ingestion pipeline exists and works, but the corpus is 1% of the PRD target. No automation to fetch the remaining 495.

---

### FUNC-10: Damodaran fixture covers only 4 sectors

**Location:** `data/datasets/damodaran/v20260627/betas.csv`

Only Technology, Financials, Industrials, Consumer. A production deployment needs all ~90+ Damodaran industry sectors. Any deal outside these 4 will use fallback defaults.

---

### FUNC-11: No email verification on registration

**File:** `services/auth/src/fany_auth/routes/register.py:52`

Registration issues tokens immediately without email verification. For a PE platform, this enables account squatting (attacker registers with victim's email before victim joins).

---

### INFRA-3: No resource limits on any container

**Files:** `infra/docker-compose.yml`, `infra/docker-compose.prod.yml`

No `deploy.resources.limits` anywhere. A runaway LLM extraction job can OOM-kill neighbors on the same host. PRD requires "cost-efficient, ops-excellent."

---

### INFRA-4: Services missing `depends_on` for FalkorDB/MinIO

**File:** `infra/docker-compose.yml`

Multiple services reference `FALKORDB_URL` and `MINIO_*` in env but declare no dependency on those containers. Race condition on startup.

---

### INFRA-5: No logging driver configuration

No `logging:` config in any compose file. Default `json-file` driver has no rotation — unbounded disk growth in production.

---

### TEST-1: No code coverage measurement in CI

`pytest-cov` not installed. No coverage gate. For a financial platform, minimum 80%+ should be enforced.

---

### TEST-2: Rate limiter explicitly disabled in all tests

**File:** `tests/auth/conftest.py`

`_rl._ENABLED = False` means the rate-limit code path has zero test coverage. No test verifies 429 fires.

---

### TEST-3: No integration tests run in CI

All `REQUIRES_INFRA` tests (Postgres store, FalkorDB, Redis) are gated and never execute in CI.

---

### TEST-4: Load test is a placeholder

**File:** `tests/infra/test_load_ingestion.py`

Contains only `pytest.skip()`. The "50-page PDF within 60s" criterion is never tested.

---

## 5. NEW Findings — P3 (Polish / Hardening)

| ID | Issue | Location |
|:--|:--|:--|
| P3-1 | Password: only min_length=8, no complexity/breach-list check | `auth/models/password.py:22` |
| P3-2 | JWT uses HS256 (symmetric); RS256 recommended for microservices | `auth/settings.py:51` |
| P3-3 | MFA enable doesn't require password re-confirmation | `auth/routes/mfa.py:33` |
| P3-4 | Login error leaks user_id to unauthenticated caller | `auth/routes/session.py:46` |
| P3-5 | TOTP `valid_window=1` allows 90s replay without tracking | `auth/services/totp_service.py:39` |
| P3-6 | Billing auth trusts BFF-stamped headers (X-User-Role) unconditionally | `billing/routes/_auth.py:39` |
| P3-7 | DCF ignores country/region/sector params | `models/dcf.py` |
| P3-8 | No CORS configuration on auth service | auth service |
| P3-9 | Rate limiter can be silently disabled via env var | `auth/middleware/rate_limit.py:13` |
| P3-10 | Graph asyncio.run_in_executor deprecation in Python 3.12+ | `agents/router/graph.py:246` |

---

## 6. PRD Layer Compliance Matrix

| PRD Layer | Component | Status | Score |
|:--|:--|:--|:--|
| **L1: Ingestion** | Docling integration, upload API, encryption-at-rest, delete endpoint, pagination | ✅ Implemented | 85% |
| **L2: Extraction & Graph** | Financial entity schema (11 node types, 8 edge types), IFRS normaliser (86 mappings, 6 jurisdictions), cross-document linker (LangGraph), vector store, Presidio | ✅ Implemented | 90% |
| **L3: Accounting Agents** | All 5 specialists (revenue, expense, working capital, balance sheet, management), deer-flow contract (LangGraph), confidence aggregation, resumability | ✅ Implemented | 95% |
| **L4: Rules Engine** | 76 CFI rules (YAML DSL), versioned releases, SEC/ESMA parsers, practitioner feedback loop, Redis stream integration | ✅ Implemented | 90% |
| **L5: Financial Models** | DCF (480 lines), LBO (456 lines), 3 scenarios, Damodaran WACC, Excel export, assumptions log | ✅ Implemented (bugs: MOD-1, MOD-2) | 80% |
| **Output** | PDF export, Excel export, audit trail JSON, signed export with SHA-256 | ✅ Implemented | 85% |
| **Audit Trail** | Append-only store, provenance walker, EU AI Act Art. 12 schema versioning, feedback pipeline | ✅ Implemented | 90% |
| **Portal** | React SPA (22 components), BFF proxy layer, feedback UI, graph explorer, simulator | ✅ Implemented | 75% |
| **Billing** | Stripe integration, credit system, deal-completion consumer, tiers | ⚠️ Model mismatch with PRD | 60% |
| **Auth** | JWT, MFA (TOTP + backup), Google SSO, password reset, rate limiting | ⚠️ Critical security gaps | 55% |
| **Infra** | Docker Compose (26 services), prod overlay, dev overlay, CI pipeline | ⚠️ 2 Dockerfiles broken (models, ingestion) | 75% |
| **Moat: Data accumulation** | Vector store exists but off by default | ⚠️ Not accumulating | 40% |
| **Moat: Feedback loop** | Fully wired (audit→feedback→rules→pending version) | ✅ Implemented | 90% |
| **Moat: EU AI Act** | Presidio, audit trail, schema versioning, confidence levels | ✅ Positioned | 85% |

---

## 7. Overall Assessment

### What's Working Well

1. **Layer 3 (Agents) is production-quality.** All 5 specialists have substantive domain logic (250-360 lines each), proper IFRS citations, confidence scoring, and full test coverage. The deer-flow contract deviation is well-documented with an ADR.

2. **Audit trail is mature.** Provenance walker, signed exports, feedback pipeline, schema versioning — the EU AI Act positioning is real, not theatre.

3. **Rules engine has a working feedback loop.** The bidirectional Redis stream (audit → rules) with staged DRAFT versions requiring human activation is exactly what the PRD demands for Moat 2.

4. **Test suite is strong for this stage.** 864 tests, Hypothesis property tests, chaos/resumability coverage, hermetic Wirecard E2E in CI — well above typical early-stage quality.

5. **LLM routing is cleanly designed.** Per-category routing, circuit breaker, retry with jitter, cost tracking — production-ready.

### What Must Be Fixed Before First Client Demo

| Priority | Fix | Effort |
|:--|:--|:--|
| P0 | Call `validate_production()` at service startup (auth + portal) | 30 min |
| P0 | Move rate limiter to Redis backend | 2-4h |
| P1 | Fix Dockerfile.models CMD (`--factory`) | 5 min |
| P1 | Fix Dockerfile.ingestion (`--package fany-ingestion`) | 5 min |
| P1 | Fix LBO MOIC double-count | 15 min |
| P1 | Fix Excel export dict→dataclass rehydration | 30 min |
| P1 | Default `FANY_ENV` to production, not dev | 15 min |
| P1 | Invalidate sessions on password change | 30 min |
| P1 | Verify Google OAuth id_token signature | 1h |
| P1 | Add auth event audit logging | 2-3h |
| P2 | Add investment signal / QoE rating / EBITDA bridge endpoints | 1-2 days |
| P2 | Fix billing model to match PRD pricing | 1 day |
| P2 | Enable vector store accumulation by default | 30 min |
| P2 | Add resource limits + log rotation to compose | 1h |

### Bottom Line

The core financial analysis engine (Layers 2-4) is **production-ready**. The security perimeter (auth, secrets, session management) is **not safe to deploy**. Three changes totaling ~1 hour of work (validate_production calls + FANY_ENV default flip + Redis rate limiter) would eliminate the P0 blockers. The P1 financial bugs (MOIC, Excel crash) are quick fixes that must land before any client sees output.

The platform is approximately **80% complete** against the PRD's year-1 specification, with the remaining 20% split between security hardening (critical path) and feature gaps (investment signal, billing model alignment, data accumulation activation) that are important but not blocking for a controlled demo.
