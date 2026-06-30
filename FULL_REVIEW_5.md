# Fany — Full Comprehensive Review #5 (against PRD.md)

> **Date:** 2026-06-30
> **Scope:** Every source file, test, infrastructure artifact, and document in the
> repository, reviewed against `PRD.md` and its companion plans.
> **Prior reviews:** `FULL_REVIEW_1.md` through `FULL_REVIEW_4.md`.
> **Delta from FULL_REVIEW_4:** The commit `340cadf` claims to fix FULL_REVIEW_4 findings.
> This review verifies those fixes and performs a deeper pass across security, correctness, and deployment readiness.

---

## 0. Verification Baseline

```
uv run ruff check packages services tests     → All checks passed
uv run mypy --strict packages/                → Success: no issues in 21 source files
uv run pytest tests/e2e/ -v                   → 17 passed, 1 skipped (live-container)
uv run pytest tests/ --collect-only -q        → 864 test functions across 224 files
```

### Repository Metrics (delta from FULL_REVIEW_4)

| Metric | FULL_REVIEW_4 | FULL_REVIEW_5 | Change |
| :-- | --: | --: | :-- |
| Collected test cases | 179 | 864 | +685 (full count vs pytest-collected subset) |
| Test files | 224 | 224 | — |
| Services | 17 | 17 | — |
| CFI rules | 76 | 76 | — |
| Docker services (compose) | 26 | 26 | — |

---

## 1. FULL_REVIEW_4 Findings — Fix Verification

### 1.1 P1 Items (were deployment blockers)

| ID | Finding | Status | Evidence |
| :-- | :-- | :-- | :-- |
| INFRA-C1 | `agents` missing `networks` | ✅ **FIXED** | `docker-compose.yml:444-445` now declares `networks: [fany.internal]` |
| INFRA-C2 | `users` table missing auth columns | ✅ **FIXED** | `admin_schema.sql:26-44` now includes `password_hash`, `auth_provider`, `provider_id`, `avatar_url` |
| INFRA-C3 | FK to `organizations` before table exists | ✅ **FIXED** | `admin_schema.sql:11` creates `organizations` before `users` (line 26) |

### 1.2 P2 Items

| ID | Finding | Status | Evidence |
| :-- | :-- | :-- | :-- |
| INFRA-C4 | arq worker has no workspace packages | ⚠️ **STILL BROKEN** | `Dockerfile.arq` now COPYs packages but build context is `infra/` — files don't exist there. Build fails. |
| INFRA-C5 | presidio healthcheck port mismatch | ✅ **FIXED** | Healthcheck now probes `localhost:5000` (container port) |
| L5-G1 | Net debt always zero | ✅ **FIXED** | Extracts debt/cash from line items, computes equity bridge |
| L5-G2 | Run cache in-memory | ⚠️ **PARTIAL** | Persists to disk JSON, but rehydrated dicts fail `isinstance` checks → Excel broken after restart |
| L5-G3 | No combined Excel export | ✅ **FIXED** | `/models/{deal_id}/excel/combined` endpoint wired |
| L1-G1 | No delete endpoint | ✅ **FIXED** | `DELETE /documents/{document_ulid}` returns 204, cascades storage + DB |
| PS-G1 | Portfolio monitoring 503 stub | ➖ **STILL OPEN** | Documented year-2 deferral, no change |

### 1.3 P3 Items

| ID | Status | Notes |
| :-- | :-- | :-- |
| L1-G2 (no pagination) | ✅ FIXED | `limit`, `offset`, `deal_id` params, capped at 1000 |
| L2-G1 (falkordb not in pyproject) | ✅ FIXED | Optional dep declared |
| L5-G4 (params unused) | ⚠️ PARTIAL | LBO params forwarded; DCF ignores country/region/sector |
| L5-G5 (Damodaran fixtures) | ✅ FIXED | Committed fixtures + versioned snapshot |
| L5-G6 (NullAuditBus) | ⚠️ PARTIAL | Damodaran refresh uses Redis bus; main API path still NullAuditBus |
| L1-G3, L2-G2, L2-G3, L4-G1, L4-G2, CP-G1, CP-G2 | ➖ STILL OPEN | Unchanged |

---

## 2. NEW Findings — Critical (P0/P1)

### SEC-1 [P0] — Password reset token leaked in API response

**File:** `services/auth/src/fany_auth/routes/password.py:33`

The `POST /auth/forgot-password` endpoint returns `{"reset_sent": true, "_dev_reset_token": token}` **unconditionally** — no environment check. Any caller obtains the plaintext reset token, enabling account takeover without email access.

**Impact:** Complete authentication bypass for any user account.
**Fix:** Remove `_dev_reset_token` from response; gate behind `DEBUG=1` at minimum.

---

### SEC-2 [P1] — No rate limiting on authentication endpoints

**File:** `services/auth/src/fany_auth/routes/session.py`, `password.py`, `mfa.py`

Zero rate limiting, throttling, or account lockout on login, forgot-password, MFA verification, and token refresh. Brute-force attacks are unrestricted.

**Impact:** Credential stuffing and MFA bypass via exhaustion.
**Fix:** Add per-IP + per-account rate limits (e.g., 5 attempts/minute).

---

### SEC-3 [P1] — BFF issues bearer tokens without authentication

**File:** `services/portal/src/fany_portal/api/app.py:287-294`

`POST /bff/auth/token` accepts any `user_id` and `client_id`, issues a signed bearer token. No password, no OAuth, no verification. Anyone who can reach the BFF can impersonate any user.

**Impact:** Full impersonation if BFF is network-reachable.
**Fix:** Remove or gate behind internal-only network; require upstream auth service validation.

---

### INFRA-N1 [P1] — auth_schema.sql seeds users referencing non-existent organization

**File:** `infra/init/auth_schema.sql:81-90`

INSERT seeds a user with `organization_id = '01HK153X000000000000000009'` but no init script creates this organization. FK violation crashes first boot.

**Fix:** Add matching org INSERT to `admin_schema.sql` before user seed, or remove the seed.

---

### INFRA-N2 [P1] — billing_schema.sql references non-existent `stripe_price_id` column

**File:** `infra/init/billing_schema.sql:53`

INSERT into `license_tiers` references `stripe_price_id`, but `admin_schema.sql` creates that table without this column.

**Fix:** Add column to table definition or remove from INSERT.

---

### INFRA-N3 [P1] — teams_schema.sql ALTER TABLE on non-existent `deals` table

**File:** `infra/init/teams_schema.sql:59`

`ALTER TABLE deals ADD COLUMN IF NOT EXISTS team_id ...` — the `deals` table is never created by any init script. Fails at boot.

**Fix:** Create `deals` table in an earlier init script (e.g., a `deals_schema.sql`).

---

### INFRA-N4 [P1] — integrations_schema.sql FK to non-existent `documents` table

**File:** `infra/init/integrations_schema.sql:75`

`REFERENCES documents(id)` — the `documents` table is never created by any init SQL. Table creation fails.

**Fix:** Create `documents` table definition (or reference ingestion service's schema).

---

### L4-N1 [P1] — Missing SQL parameter binding in `activate_release`

**File:** `services/rules/src/fany_rules/store.py:376-391`

Two `cur.execute()` calls contain `%s` placeholders but do NOT pass the `(version,)` parameter tuple. `psycopg2` will raise `ProgrammingError` when activating any rule release in production.

**Fix:** Add `(version,)` as second argument to both execute calls.

---

### L5-N1 [P1] — LBO debt schedule corrupted by variable shadowing

**File:** `services/models/src/fany_models/lbo.py:154`

```python
sweep = min(opening - mandatory, available * sweep)
```

`sweep` (the rate, e.g., 0.5) is reassigned to a dollar amount on first iteration. Subsequent iterations multiply `available * (dollar amount)` instead of `available * (rate)`. Debt is fully repaid by year 2. **IRR and MOIC are overstated.**

**Fix:** Use a separate variable: `sweep_amount = min(opening - mandatory, available * sweep_rate)`.

---

### SEC-4 [P1] — Cypher injection via unvalidated `node_type` query parameter

**File:** `services/graph/src/fany_graph/store/base.py:367`

```python
match = f"MATCH (n:`{node_label}`)"
```

`node_label` arrives from HTTP query string without validation against the `NodeLabel` enum on the read path. Attacker can inject arbitrary Cypher.

**Impact:** Data exfiltration or mutation via crafted query parameter.
**Fix:** Validate `node_label` against `NodeLabel` enum before query construction.

---

## 3. NEW Findings — High (P2)

| ID | Finding | File | Impact | Fix |
| :-- | :-- | :-- | :-- | :-- |
| **SEC-5** | Hardcoded dev secrets with no production guard | `auth/settings.py:51`, `portal/settings.py:36`, `billing/settings.py:63` | Trivially exploitable if env vars omitted in deployment | Add startup assertion: refuse to boot with default secrets when `ENV != dev` |
| **SEC-6** | No file upload size limit in BFF | `portal/api/app.py:321` | `await upload.read()` with no limit → memory exhaustion DoS | Add `Content-Length` check or streaming with cap |
| **L3-N1** | `CANONICAL_TO_SPECIALIST` maps `"PropertyPlantEquipment"` but specialist uses `"PropertyPlantAndEquipment"` | `agents/router/graph.py:63` | PPE line items never routed to balance_sheet specialist | Fix mapping key |
| **L5-N2** | RunCache rehydration loses type info | `models/api/app.py:63-67` | Excel downloads broken after process restart | Deserialize to dataclass on load |
| **L5-N3** | LBO MOIC formula omits exit-year residual FCF | `models/lbo.py:392` | MOIC understated by `residual/equity0` | Use `equity_cfs[1:]` not `equity_cfs[1:-1]` |
| **INFRA-N5** | Dockerfile.arq build context mismatch | `docker-compose.yml:89` + `Dockerfile.arq:16-18` | arq image fails to build; all cron tasks non-functional | Change context to `..` or adjust COPY paths |
| **BFF-N1** | BFF uses synchronous `httpx.Client` in async handlers | `portal/clients.py:27` | Blocks event loop on every upstream call; serializes concurrent requests | Switch to `httpx.AsyncClient` |
| **NEW-PGV** | PgvectorVectorStore.retrieve param count mismatch | `graph/store/vector.py:181-205` | Crashes with `IndexError` when `deal_id` is provided | Pass vector param twice or use named params |

---

## 4. NEW Findings — Low (P3)

| ID | Finding | File |
| :-- | :-- | :-- |
| L3-N2 | `bill_and_hold` rule emits `revenue_timing` — no specialist owns this category | `data/rules/cfi/cfi_revenue_bill_and_hold.yml:15` |
| L3-N3 | Router maps `"Inventories"`, rules use `"Inventory"` (singular) — naming contract gap | `agents/router/graph.py:58` |
| L5-N4 | DCF endpoint ignores country/region/sector params | `models/api/app.py:121-140` |
| L5-N5 | PDF footnotes `<br/>` tags escaped by `_escape()` | `output/render/renderer.py:730` |
| L5-N6 | PDF footnote labels include internal `label|ulid` key | `output/render/renderer.py:726` |
| INFRA-N6 | Portal `depends_on` lacks `condition: service_healthy` | `docker-compose.yml:610-624` |
| INFRA-N7 | Duplicate trigger replacement across schema files | `admin_schema.sql:132` + `auth_schema.sql:71` |
| INFRA-N8 | `deer-flow` service is still a dead `sleep infinity` container | `docker-compose.yml` |
| CP-G1 | No URL routing in portal SPA (no deep-linking) | `portal/src/App.tsx` |
| CP-G2 | BFF monolithic (3,553 lines across 2 files) | `portal/api/app.py` + `clients.py` |
| PKG-G2 | fany-obs tracing/logging still untested | `packages/fany-obs/` |
| CI-N1 | No coverage enforcement in CI | `.github/workflows/ci.yml` |
| CI-N2 | No security scanning (pip-audit) | `.github/workflows/ci.yml` |

---

## 5. PRD Compliance Summary — Layer by Layer

| Layer | PRD Status | Key Change from R4 |
| :-- | :-- | :-- |
| 1 — Ingestion | ✅ FULFILLED | Delete + pagination added |
| 2 — Knowledge Graph | ✅ FULFILLED | falkordb optional dep fixed; Cypher injection is a security bug, not a PRD gap |
| 3 — Analysis Agents | ✅ FULFILLED | PPE routing bug found but agents are real and comprehensive |
| 4 — Rules Engine | ✅ FULFILLED | activate_release SQL bug found; 76 rules quality confirmed high |
| 5 — Financial Models | ⚠️ PARTIALLY FULFILLED | LBO math is wrong (sweep bug corrupts debt schedule + MOIC) |
| Output | ✅ FULFILLED | PDFs render correctly; cosmetic footnote issues only |
| Audit Trail | ✅ FULFILLED | Append-only, signed, versioned — unchanged |
| Portal | ✅ FULFILLED | Feature-complete; security issues are deployment concerns |
| Platform Services | ✅ FULFILLED | Full SaaS stack; security issues in auth flow |
| EU AI Act | ✅ FULFILLED | Production-ready compliance posture |

---

## 6. Security Findings Summary

| Severity | ID | Category | Description |
| :-- | :-- | :-- | :-- |
| **P0** | SEC-1 | Auth bypass | Reset token in response body (account takeover) |
| **P1** | SEC-2 | Brute force | No rate limiting on auth endpoints |
| **P1** | SEC-3 | Auth bypass | BFF issues tokens without credentials |
| **P1** | SEC-4 | Injection | Cypher injection via `node_type` query param |
| **P2** | SEC-5 | Secrets | Hardcoded dev secrets with no production guard |
| **P2** | SEC-6 | DoS | Unbounded upload in BFF |

---

## 7. Infrastructure Findings Summary

| Severity | ID | Category | Description |
| :-- | :-- | :-- | :-- |
| **P1** | INFRA-N1 | Schema | User seed FK violation (missing org) |
| **P1** | INFRA-N2 | Schema | billing INSERT references non-existent column |
| **P1** | INFRA-N3 | Schema | ALTER on non-existent `deals` table |
| **P1** | INFRA-N4 | Schema | FK to non-existent `documents` table |
| **P2** | INFRA-N5 | Docker | arq build context mismatch (cron non-functional) |
| **P3** | INFRA-N6 | Docker | Portal starts before deps healthy |
| **P3** | INFRA-N7 | Schema | Duplicate trigger overwrite |
| **P3** | INFRA-N8 | Docker | deer-flow dead container |

---

## 8. Correctness Findings Summary

| Severity | ID | Category | Description |
| :-- | :-- | :-- | :-- |
| **P1** | L5-N1 | Math | LBO sweep variable shadowing → debt repaid too fast → IRR/MOIC wrong |
| **P1** | L4-N1 | SQL | activate_release missing params → crash on production Postgres |
| **P2** | L3-N1 | Routing | PPE nodes never reach balance_sheet specialist |
| **P2** | L5-N2 | Cache | Excel export broken after restart |
| **P2** | L5-N3 | Math | LBO MOIC understated (exit-year residual omitted) |
| **P2** | NEW-PGV | SQL | pgvector retrieve crashes with deal_id filter |

---

## 9. Test Suite Assessment

**Verdict: GENUINE, NOT THEATRE.**

- 864 test functions across 224 files
- Mock-to-assertion ratio: 1:7.7 (healthy)
- Property-based tests (Hypothesis), chaos tests, golden snapshots, E2E gate
- All services hermetic by default (in-memory stores)
- No `assert True` / trivially-passing patterns

**Gaps:**
- No coverage enforcement (unknown actual line coverage)
- No security scanning in CI
- `AuditEnvelope`, `PageProvenance`, `Storage` protocol untested
- Tracing/logging modules untested

---

## 10. Comparison with FULL_REVIEW_4

| Dimension | FULL_REVIEW_4 | FULL_REVIEW_5 |
| :-- | :-- | :-- |
| P0 items | 0 | **1 NEW** (reset token leak) |
| P1 items | 3 (all infra) | 3 fixed, **9 NEW** (4 schema + 2 security + 2 correctness + 1 SQL) |
| P2 items | 8 | 5 fixed/partial, **8 NEW** |
| P3 items | 21 | 3 fixed, **13 active** |
| M9 gate | Green | Green (unchanged) |
| LBO model | Reported correct | **INCORRECT** (sweep bug) |
| Security posture | Not assessed | **3 critical auth issues** |
| Docker boot | 3 blockers | 3 fixed, **4 new schema blockers** |

**Key insight:** FULL_REVIEW_4 found deployment wiring issues. FULL_REVIEW_5 finds **security vulnerabilities** (the reset token leak is a P0) and **financial model correctness bugs** (the LBO sweep bug produces wrong IRR/MOIC). The M9 gate passes because tests use in-memory stores and don't exercise the broken Postgres paths or the LBO sweep with realistic multi-year schedules.

---

## 11. What Is Genuinely Excellent (unchanged)

1. **Architecture fidelity** — 5-layer PRD stack maps 1:1 to services
2. **Hermetic-by-default** — All 17 services boot in-memory
3. **Audit trail** — Append-only, signed, versioned, EU AI Act compliant
4. **Resumability** — LangGraph checkpointer + idempotent writes
5. **Fault tolerance** — Circuit breaker + retry + graceful degradation
6. **Rules engine** — 76 high-quality CFI rules, property-tested isolation
7. **Wirecard demo** — All 4 PRD red flags surface hermetically
8. **Test quality** — 864 genuine tests with healthy assertion density
9. **Specialist agents** — Real forensic accounting logic, not stubs
10. **Platform completeness** — Full SaaS stack on top of analysis core

---

## 12. Recommended Fix Priority

### Immediate — Security (before any deployment)

1. **SEC-1 [P0]:** Remove `_dev_reset_token` from forgot-password response
2. **SEC-3 [P1]:** Gate BFF token endpoint behind auth service validation
3. **SEC-4 [P1]:** Validate `node_type` against enum before Cypher interpolation
4. **SEC-2 [P1]:** Add rate limiting to auth endpoints
5. **SEC-5 [P2]:** Add startup assertion against default secrets in production

### Immediate — Correctness (before any client demo)

6. **L5-N1 [P1]:** Fix LBO sweep variable shadowing
7. **L5-N3 [P2]:** Fix MOIC formula to include exit-year residual
8. **L4-N1 [P1]:** Add missing SQL params to `activate_release`

### High — Infrastructure (blocks Docker Compose boot)

9. **INFRA-N1:** Add organization seed before user seed
10. **INFRA-N2:** Add `stripe_price_id` column to `license_tiers` definition
11. **INFRA-N3:** Create `deals` table in init scripts
12. **INFRA-N4:** Create `documents` table in init scripts
13. **INFRA-N5:** Fix arq Dockerfile build context

### Medium — Functional

14. **L3-N1:** Fix PPE canonical name in router mapping
15. **L5-N2:** Deserialize run cache to dataclasses on reload
16. **BFF-N1:** Switch to async httpx
17. **NEW-PGV:** Fix pgvector param count
18. **SEC-6:** Add upload size limit in BFF

### Low — Polish (defer to M10+)

19. All P3 items (cosmetic, documentation, naming contract gaps)

---

## 13. Conclusion

The Fany codebase remains a **well-architected, PRD-faithful implementation**. The FULL_REVIEW_4 P1 deployment blockers (network isolation, schema ordering) are fixed.

**However, this deeper review surfaces three categories of concern:**

1. **Security (P0 + 3×P1):** The password reset token leak is a critical vulnerability. The BFF token endpoint and missing rate limiting are deployment blockers for any publicly-exposed instance. The Cypher injection allows data exfiltration.

2. **Financial model correctness (P1):** The LBO debt schedule is wrong. The sweep variable shadowing causes premature debt payoff, inflating IRR and MOIC. For a product whose core value proposition is *auditable financial analysis*, this must be fixed before any client demo.

3. **Docker Compose boot (4×P1):** Four schema init scripts reference tables/columns that don't exist. First `docker compose up` will fail on a fresh database.

The M9 gate passes because it tests the happy path with in-memory stores. The bugs above are in **production code paths** (Postgres, multi-year LBO schedules, network-exposed auth endpoints) that the hermetic test suite doesn't exercise.

| Verdict | Status |
| :-- | :-- |
| PRD compliance (code) | ✅ **FULL** (except LBO correctness) |
| Security posture | ❌ **P0 VULNERABILITY** — must fix before deployment |
| Financial model correctness | ❌ **LBO WRONG** — must fix before client demo |
| Docker Compose boot | ❌ **4 P1 SCHEMA BLOCKERS** — must fix before deployment |
| Code quality | ✅ **EXCELLENT** — ruff + mypy strict clean |
| Test suite | ✅ **GENUINE** — 864 tests, good assertion density |
| EU AI Act | ✅ **PRODUCTION-READY** |
| M9 gate | ✅ **GREEN** (but doesn't cover the critical bugs) |
