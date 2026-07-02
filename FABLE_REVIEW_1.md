# FABLE_REVIEW_1 — Comprehensive review vs PRD.md, PLAN.md, PLAN_ADDITION_1.md

> Reviewer: Agent Fable (Claude Fable 5) · Date: 2026-07-02 · For: Agent Opus to fix.
> Scope: full repo at commit `89738d7` checked against `PRD.md`, `PLAN.md`, `PLAN_ADDITION_1.md`.
> Every finding cites file:line. Findings are ranked: **P1** (broken in production / money / gate
> failure), **P2** (security or explicit spec requirement not met), **P3** (correctness polish,
> doc/spec drift). Verified-working items are listed at the end so effort goes only to real gaps.

## 0. Automated verification (all green)

| Check | Result |
| :-- | :-- |
| `uv run ruff check packages services tests` | pass |
| `uv run pytest tests -m "not integration and not load"` | pass (exit 0) |
| `uv run mypy --strict packages` | pass (22 files) |
| `cd portal && npx vitest run` | pass (30 files, 0 fail) |

The hermetic M9 Wirecard gate (`tests/e2e/test_wirecard.py`, `tests/e2e/test_red_flags.py`)
asserts all four PRD red-flag categories, signed audit export, one-page PDF = exactly 1 page.
Good. The problems below are things the test suite does **not** cover.

---

## P1 — Deployment blockers

### P1-1. `POST /bff/auth/token` calls an endpoint that does not exist → portal login is bricked in every non-dev environment

`services/portal/src/fany_portal/api/app.py:337-348` (SEC-3 gate):

```python
if os.environ.get("FANY_ENV", "production") != "dev":
    auth_url = _settings().auth_base_url.rstrip("/") + "/auth/validate-session"
    ...
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="authentication required")
```

`grep -rn "validate-session" services/` → the **only** hit is this call site. The auth service
(`services/auth/src/fany_auth/routes/session.py`) implements `/auth/login`, `/auth/refresh`,
`/auth/logout`, `/auth/me` — there is no `/auth/validate-session`. FastAPI will return 404,
the BFF maps it to 401, and **no user can ever obtain a BFF token when `FANY_ENV != dev`**.
The whole portal is unusable in production. No test exercises the non-dev branch (all portal
tests run hermetic/dev), which is why this survived seven reviews.

**Fix (pick one):**
1. Implement `POST /auth/validate-session` in `fany_auth` (verify the forwarded Bearer JWT via
   `decode_access_token`, check `payload["sub"] == body.user_id`, 200/401), or
2. Drop the extra hop: have the BFF verify the AGENTS_15 JWT locally (it already shares no
   secret — pass `AUTH_JWT_SECRET` or use RS256 public key) and mint the HMAC principal from
   the JWT claims (`sub`, `org_id`) instead of trusting the request body.
   Option 2 also fixes P1-2 and P2-2 in one move.
Add a test with `FANY_ENV=production` + a stub auth service proving token issuance works.

### P1-2. AGENTS_15 auth service is built but not wired to the portal — M8.5 gate fails end-to-end

PLAN_ADDITION_1 §16 M8.5 gate: *"Login with email/password, Google OAuth, roles enforced."*
The auth service implements everything (register/login/MFA/SSO/Google — see
`services/auth/src/fany_auth/routes/`), but the browser can never reach it:

- `portal/src/components/Login.tsx:42-62` — the login form has **no password field**. It submits
  self-asserted `user_id` + `client_id` + optional deal IDs to `/bff/auth/token`
  (`portal/src/lib/bff.ts:199-218`). Email/password auth is never exercised by the UI.
- `portal/src/components/Login.tsx:66` — "Sign in with Google" links to `/auth/google` **on the
  portal origin (:8089)**. The BFF has no `/auth/google` route and no proxy to the auth service
  (grep `auth/google` in `services/portal/src` → zero hits). Clicking the button is a dead end
  (SPA catch-all or 404).
- `infra/docker-compose.yml:823` — `GOOGLE_REDIRECT_URI` defaults to
  `http://localhost:8089/auth/google/callback`, a route nothing serves.
- The BFF never resolves the principal's `role` from a verified token; the `whoami` response
  (`app.py:357-363`) carries no role, so the SPA cannot gate the Admin tab (see P3-3).

**Fix:** proxy the auth flows through the BFF (`/bff/auth/login` → `fany_auth /auth/login`,
`GET /auth/google` + `GET /auth/google/callback` passthrough routes on the portal app so the
redirect URI resolves), replace the Login form with email/password, store the AGENTS_15 JWT,
and derive the BFF principal from it (see P1-1 option 2). Acceptance: a user registered via
`POST /auth/register` can log in through the browser with email+password, and the Google
button completes the documented §10.1 flow against a mock.

### P1-3. Stripe webhook handling is not idempotent — retries double-allocate deal credits

`services/billing/src/fany_billing/services/webhook_service.py:80-112` (`_on_invoice_paid`):
`self._credits.allocate(...)` runs unconditionally, then `record_invoice(...)` appends a row.
Stripe **guarantees** at-least-once delivery and retries until it gets a 2xx; the same
`invoice.paid` event delivered twice grants the org 2× `included_deals` credits. There is no
check of `event["id"]` or `invoice["id"]` against already-processed events
(`grep -rn idempot services/billing/src` → only *outbound* Stripe calls use idempotency keys,
`stripe_client.py:58`; the *inbound* path has none). The `billing_history.stripe_invoice_id
UNIQUE` constraint (PLAN_ADDITION_1 §11.1) can't save it: allocation happens before the insert,
and the in-memory store doesn't enforce uniqueness anyway.

**Fix:** in `WebhookService.handle`, dedup on the Stripe event id (or in `_on_invoice_paid`,
skip when `stripe_invoice_id` already exists in billing history — check *before* allocating).
Persist processed event ids in the billing store. Add a test that delivers the same
`invoice.paid` payload twice and asserts credits are allocated once.

---

## P2 — Security / explicit spec requirements not met

### P2-1. Multi-tenant isolation is not enforced — any principal can read any client's data

PLAN_ADDITION_1 §8.4: *"Multi-tenant: users from org A cannot see org B's data."* Today:

- `services/portal/src/fany_portal/auth.py:40-43` — `Principal.can_access_deal` returns `True`
  for **every deal** when the allow-list is empty, and the allow-list is *chosen by the caller*
  at login (`TokenRequest.deal_ids`, `app.py:332-355`; the Login form even has a free-text
  "Deal IDs" input). Deal scoping is self-asserted, i.e. authz theater.
- `services/portal/src/fany_portal/api/app.py:505-507` — `GET /bff/agents/runs` returns
  `_agents().list_runs()` with **no principal filter at all**: client A sees client B's run ids,
  deal ids, statuses.
- There is no org/client check anywhere in the BFF: `client_id` on the token is forwarded as a
  header but never validated against the deal's owning client.

**Fix:** derive `deal_ids`/`org_id` server-side from the authenticated user (blocked on P1-2),
filter `list_runs` by the principal's client/deals, and treat an empty allow-list as *no*
access rather than *all* access once real auth is in place.

### P2-2. Billing identity hack: `user_id` forwarded as the org id

`services/portal/src/fany_portal/api/app.py:294-301` — `_org_id_for(principal)` returns
`principal.user_id` and the comment admits it. Every `/bff/billing/*` call therefore keys
subscriptions/credits/invoices to the *user*, not the organization; two users of the same org
get independent billing views and credits are debited against the wrong entity. AGENTS_15
already stamps `org_id` on the JWT (`jwt_service.py:66-76`) — it's unused because of P1-2.

**Fix:** carry `org_id` on the BFF principal (from the verified JWT) and forward that.

### P2-3. PLAN_ADDITION_1 §8.4 row-level security: absent

`grep -rni "row level" infra/` → nothing. All Postgres schemas (`infra/init/*.sql`,
`infra/migrations/versions/*.py`) create tables without RLS policies; isolation rests entirely
on application `WHERE` clauses. The plan lists RLS explicitly. Either implement policies keyed
on `organization_id` (settings/teams/billing/notifications tables all carry it) or record a
signed-off deviation in `docs/security.md` explaining why app-level scoping suffices for v1.

### P2-4. Audit retention policy (§8.3: "7 years") not implemented anywhere

`grep -rni retention services/audit docs/security.md` → nothing. Append-only is tested
(`tests/audit/test_append_only.py`) but there is no retention configuration, no documented
policy, and nothing prevents an ops cleanup from deleting rows early. Minimum fix: document the
7-year requirement in `docs/security.md` + `docs/compliance/eu_ai_act.md` (Art. 12
record-keeping) and add a `AUDIT_RETENTION_YEARS=7` setting the export/store layer refuses to
violate.

### P2-5. Dev-mode defaults disable two security gates at once

`infra/docker-compose.yml:661,833` sets `FANY_ENV: ${FANY_ENV:-dev}`. Under the default
`docker compose up`:

- `POST /bff/auth/token` mints tokens with **no credential check** (`app.py:337`), and
- webhook SSRF validation is skipped entirely
  (`services/integrations/src/fany_integrations/routes/webhooks.py:36-38` returns before the
  private-IP check when `FANY_ENV == "dev"`).

The code defaults to `"production"` when the var is unset (good), but compose re-defaults it to
`dev`, so the shipped artifact is open by default and `docker-compose.prod.yml` does **not**
override `FANY_ENV`. **Fix:** set `FANY_ENV: production` in `docker-compose.prod.yml` (one
line) and note the dev posture in `docs/security.md`.

### P2-6. Google OAuth `aud`/`iss` verification is skip-on-absent

`services/auth/src/fany_auth/services/google_oauth.py:190-198`:

```python
if iss and iss not in VALID_ISSUERS: ...
if aud and aud != self.client_id: ...
```

PLAN_ADDITION_1 §10.1 Security: *"Verify `aud` claim matches client ID; verify `iss` claim."*
A payload that simply omits `iss`/`aud` (the `userinfo` endpoint never returns them, and a
non-Google-shaped tokeninfo response could omit them) passes both checks. Practical risk is
moderated because the code-exchange path authenticates with the client secret, but the mobile
`verify_id_token` path should **require** `aud == client_id` and `iss ∈ VALID_ISSUERS`, not
tolerate their absence. Flip the conditions to fail-closed on the tokeninfo paths.

---

## P3 — Correctness polish and spec drift

### P3-1. DCF capex assumption is mislabeled "reported" whenever it was actually defaulted

`services/models/src/fany_models/dcf.py:80-82` defaults capex to `0.06 * revenue` when the
line item is absent; `dcf.py:528-539` then records the assumption with
`derived=not bool(_line_value_reported_capex(base))`, and `_line_value_reported_capex` checks
`base["capex"] > 0.0` — which is now true *because of the default*. So a defaulted capex is
logged as reported (`derived=False`). PRD Layer-2 requires assumptions to "clearly label
inputs derived vs reported"; this poisons the audit trail. **Fix:** capture a
`capex_was_defaulted` bool at derivation time in `_free_cash_flow_base` and use it.

### P3-2. Dashboard summary cache (§9.3) not implemented

PLAN_ADDITION_1 §9.3: *"Cache dashboard summary in Redis with 5-minute TTL. Invalidate on deal
status change."* `services/dashboard/src/fany_dashboard/` has no Redis client, and the
`dashboard` compose service gets no `REDIS_URL` (`infra/docker-compose.yml:704-742`). Either
implement it (compose already runs Redis) or record the deviation — the service fans out to 4
upstream services per request, so this is also a real latency item once deal counts grow.

### P3-3. Portal navigation deviates from §2.3 routes; Admin tab visible to non-admins

`portal/src/App.tsx:21-46` implements dashboard/settings/admin as client-side **tabs** with no
URL router. §2.3 specifies `portal/src/routes/{dashboard,settings,admin}` and M8.5's gate says
"protected routes redirect", which is unverifiable without routes. The Admin tab renders for
every user (server 403s the data calls, but the UX is wrong and screenreaders announce a dead
tab). Minimum: expose `role` in `/bff/auth/whoami` and hide/disable the Admin tab; ideal: adopt
URL routing (deep-linkable deal workspaces are also a PE-workflow expectation — "PDF travels,
dashboard requires login" is the PRD's own bar for shareability).

### P3-4. deer-flow container claimed but absent; shim docstring contradicts compose

The PRD/PLAN mandate deer-flow; the implemented in-process shim is a **documented, signed-off
deviation** (`docs/adr/0001-deer-flow-in-process-shim.md`) — acceptable. But
`services/agents/src/fany_agents/harness/deerflow.py:29-31` says *"the deer-flow compose
container is kept as the runtime image placeholder"* and `infra/.env.example:8` describes it,
while `infra/docker-compose.yml` contains **no `deer-flow` service**. Make the docs match
reality (drop the container claim from the docstring/ADR/env comments, or add the placeholder
service).

### P3-5. SEC comment-letter corpus is 5 synthetic samples

`data/rules/sec/` holds five 716-byte synthetic letters; `data/rules/esma/` is a placeholder.
PRD Layer-4 calls for parsing ~500 real SEC comment letters. CFI base rules are healthy
(76 rules in `data/rules/cfi/`, within the PRD's 60–80 band) and `scripts/ingest_sec_corpus.py`
exists, so the pipeline is there — the *corpus* isn't. Record this as an explicit data-debt
item (month-N task) rather than leaving the demo-sized corpus looking finished.

### P3-6. BFF rate-limiter state grows without bound

`services/portal/src/fany_portal/api/app.py:160,173-184` — `_portal_rl_hits` is a dict keyed by
client IP; deques are pruned per-request but **keys are never evicted**, so a scanner cycling
IPs grows memory indefinitely. Cap the dict (LRU / periodic sweep of empty deques).

### P3-7. Inline `__import__("json")` in billing webhook route

`services/billing/src/fany_billing/routes/webhooks.py:41` uses `__import__("json")` and the
module defines an unused `_dumps` helper right below (`webhooks.py:49-52`). Import json at the
top, delete the dead helper. (PRD: "senior-engineer code, not verbose intern.")

### P3-8. `POST /bff/auth/token` is exempt from nothing — but has no dedicated rate limit

Login/token issuance shares the general 100 req/min per-IP limiter only. Auth endpoints
normally get a much tighter bucket (the auth service itself has `middleware/rate_limit.py`, but
the BFF token mint bypasses the auth service entirely — see P1-1/P1-2). Once the auth flows are
proxied through the BFF, ensure the auth-service limiter actually sits in the path.

---

## Verified working (no action needed)

- **Monorepo layout, compose, health checks** exactly per PLAN §2.1/§6: 16 services + postgres
  (timescaledb-ha/pgvector), falkordb, minio, redis, presidio×2, jaeger, arq scheduler; every
  service exposes `/healthz`+`/readyz`; prod override (`docker-compose.prod.yml`) drops internal
  host ports and isolates `fany.edge` to the portal only. `infra/.env` is git-ignored, no real
  secrets in repo.
- **LLM routing** per PRD: `fany_llm.get_client/chat_complete` with `LLM_<CAT>_OPENAI_*` env,
  categories `fast_extract/judgment/critical_flag(+embeddings)`, retry w/ Retry-After, circuit
  breaker, cost tracking.
- **M9 gate**: hermetic Wirecard E2E surfaces **4/4** PRD red flags with confidence +
  recommended verification + audit rows; signed deterministic audit export; one-page PDF is one
  A4 page; `make e2e` documented and asserted.
- **Rules engine** (AGENTS_04): deterministic evaluator with per-firing audit events, 76 CFI
  rules, versioned releases, feedback consumer on the `fany:feedback` stream, training export.
- **Adjusted-financials contract + 5 specialists** present (`services/agents/specialists/`),
  confidence aggregation, resumable runner, postgres-persisted runs.
- **Output layer** matches PRD Layer 1/2: signal, QoE rating, valuation range, EBITDA bridge,
  adjustment log w/ confidence, red flags ranked, coverage map, Excel export, audit JSON ref.
- **Settings defaults apply to new analyses** (M8.7 gate): BFF merges `analysis_defaults` into
  `POST /bff/agents/run` (`app.py:479-490`).
- **PLAN_ADDITION_1 endpoint coverage** is essentially complete across dashboard, settings,
  admin (incl. SSE audit stream, maintenance mode, storage stats, rollout %), teams,
  integrations (webhooks w/ HMAC + retries + SSRF validation, data-room providers incl. mocks,
  hashed API keys), branding (domains, TLS status, email templates), notifications
  (types + unread-count + read-all).
- **EU AI Act evidence pack** exists (`docs/compliance/eu_ai_act.md` + `tests/e2e/test_compliance_pack.py`),
  Presidio anonymisation wired in ingestion + audit with a compose container.
- **Doc encryption**: AES-256-GCM envelope before MinIO (`fany_ingestion/crypto.py`).
- **JWT service**: HS256/RS256 seam, 15-min access + refresh-with-sid, `type` discrimination.

## Suggested fix order for Agent Opus

1. P1-1 + P1-2 + P2-1 + P2-2 together (one auth-integration workstream: BFF verifies AGENTS_15
   JWT, principal carries org/role, SPA gets real login + Google proxy routes, list_runs scoped).
2. P1-3 (webhook idempotency — small, isolated, money).
3. P2-5 (one-line compose fix) and P2-6 (fail-closed claim checks).
4. P2-3/P2-4 (RLS + retention: implement or write the signed-off deviation).
5. P3 items in order; P3-1 and P3-6 are quick wins.
