# PLAN_ADDITION_1 — Implementation Review

> Review of the new-agent implementation (AGENTS_12–19) against
> `PLAN_ADDITION_1.md`. Captures what is implemented + verified, the evidence
> gathered, and the gaps that remain. Authoritative state = current worktree
> as of the review date.

## 1. Summary

The eight new agents introduced by `PLAN_ADDITION_1.md` are **implemented and
verified** against their agent specs and the plan's feature specifications.
All eight have FastAPI services, portal BFF routes, SPA components, infra
schema + compose wiring, env documentation, smoke targets, and passing tests
(unit + portal Vitest). Ruff and `mypy --strict` are clean for every new
service.

One plan-level feature — **§15 Notification System** (the standalone
notification inbox/queue + `/notifications` endpoints) — is **not implemented
as a dedicated surface**. A `NotificationSink` seam exists in the billing
service for best-effort fan-out, and per-user notification *preferences* live
in the settings service, but the `notifications` / `notification_preferences`
tables and the `GET/POST /notifications*` endpoints from §15.3 are absent.
See §10 below.

## 2. Verification evidence

| Check | Command | Result |
| :-- | :-- | :-- |
| New-agent unit tests | `pytest tests/{dashboard,settings,admin,auth,billing,teams,integrations,branding,portal} -q` | All pass (2 expected skips in `tests/portal`) |
| Full unit suite | `pytest tests -m "not integration and not load" -q` | All pass |
| Portal SPA tests | `npm run test` (Vitest) | 27/27 pass across 8 files |
| Portal TS build | `npx tsc -b` | exit 0 |
| Lint | `ruff check services/{dashboard,settings,admin,auth,billing,teams,integrations,branding,portal} tests/{...}` | All checks passed |
| Type check | `mypy --strict` per new service module | Success, no issues (5–35 files each) |
| App import smoke | import all 9 service apps | `all apps import ok` |
| Compose wiring | `infra/docker-compose.yml` | 8 new services + portal `depends_on` |

## 3. Agent-by-agent audit

### AGENTS_15 — Auth & RBAC (M8.5) ✅

- `services/auth/` workspace member `fany-auth` (port 8093).
- Routes: `POST /auth/{login,logout,refresh}`, `GET /auth/me`,
  `POST /auth/{forgot-password,reset-password,change-password}`,
  `GET /auth/google{,/callback}`, `POST /auth/google/mobile`,
  `POST /auth/register` (disabled by default).
- JWT service (`fany_auth.services.jwt_service`): HS256 access tokens (15 min)
  carrying the §2.4 claim set (`sub,email,role,org_id,permissions,iat,exp,jti`)
  + refresh tokens (7 d, single-use, `sid` claim).
- `CurrentUser` + `get_current_user` middleware is the single verify path;
  `require_permission` / `require_role` / `require_org_access` RBAC deps build
  on it. Cross-org access → 403; expired/tampered tokens → 401.
- Google OAuth via `httpx` (hermetic with `MockTransport` in tests); `iss` +
  `aud` claims verified (§3.2).
- Password hashing uses Argon2id (`argon2-cffi`) rather than the spec's
  suggested bcrypt/passlib — OWASP-recommended and already a transitive
  workspace dep. Documented in `services/auth/src/fany_auth/services/password_service.py`.
- In-memory store seeds `admin@fany.example` / `analyst@fany.example` so
  `POST /auth/login` works out of the box; postgres backend lazy-constructed
  from `AUTH_DATABASE_URL`.
- Schema: `infra/init/auth_schema.sql` (`users`, `sessions`,
  `password_resets`, + MFA/SSO tables from AGENTS_16).
- Tests: `tests/auth/{test_session,test_google_oauth,test_rbac,test_password,
  test_mfa,test_sso,test_sso_robustness}.py` — 55 test functions.

### AGENTS_12 — User Dashboard (M8.6) ✅

- `services/dashboard/` (`fany_dashboard`, port 8090). Pure aggregator —
  owns no DB state.
- Endpoints: `GET /dashboard/{summary,pipeline,recent-analyses,usage}`.
  BFF mirrors as `/bff/dashboard/*` (auth-required, principal-scoped).
- Signal derivation reuses `fany_output.contracts.signal_for` (no second
  vocabulary); EBITDA-adjustment delta % derived from `AdjustedFinancials`.
- License tier + included deals from env (`FANY_LICENSE_TIER`,
  `FANY_LICENSE_DEALS_INCLUDED`) with a `LicenseSource` seam for AGENTS_16.
- `degraded[]` array on every response for partial upstream outages
  (mirrors the hermetic-by-default posture).
- SPA: `portal/src/components/Dashboard.tsx` + `Dashboard.test.tsx`.
- Tests: `tests/dashboard/{test_summary,test_pipeline,test_recent_analyses,
  test_usage,test_degraded,test_scoping}.py`.

### AGENTS_13 — Settings (M8.7) ✅

- `services/settings/` (`fany_settings`, port 8091).
- `GET /settings` + `PUT /settings/{notifications,analysis,exports,appearance}`.
  Section bodies validated with Pydantic models → 422 on invalid enum.
- Analysis-defaults seam (§3.1): `POST /bff/agents/run` fetches the user's
  `analysis_defaults` from the settings service, merges over the per-analysis
  body (best-effort — settings outage never blocks a run).
- Appearance helpers (`applyTheme`, `formatDate`, `formatNumber`) in
  `portal/src/lib/bff.ts`.
- Schema: `infra/init/settings_schema.sql` (`user_preferences`).
- SPA: `portal/src/components/settings/{Notifications,AnalysisDefaults,
  ExportFormats,Appearance,Integrations,Security,Billing,Branding,
  EmailTemplates}Section.tsx` + `SettingsSections.test.tsx`.

### AGENTS_14 — Admin Panel (M8.8) ✅

- `services/admin/` (`fany_admin`, port 8092).
- Users, organizations, licenses, features, audit logs, system status,
  maintenance mode, LLM providers — all routes under `/admin/*`.
- `require_admin` dependency → 401 missing principal, 403 non-admin.
- Maintenance-mode middleware gate: non-admin callers get 503 with
  `Retry-After` when maintenance is on; the toggle endpoint stays reachable.
- **AGENTS_14 ↔ AGENTS_08 bidirectional**: every admin action writes a local
  `audit_logs` row AND publishes an `AuditEvent` to AGENTS_08 via
  `HttpAuditEventSink` (best-effort; `NullAuditEventSink` hermetic default).
  SSE stream at `GET /admin/audit-logs/stream`.
- Feature-flag resolution mirrors §5 (org override → global + rollout %).
- Schema: `infra/init/admin_schema.sql` (`users`, `organizations`,
  `license_tiers`, `audit_logs`, `feature_flags`,
  `feature_flag_overrides`).
- Tests: `tests/admin/{test_users,test_organizations,test_features,
  test_audit,test_audit_sse,test_system,test_rbac}.py`.

### AGENTS_16 — Billing & MFA (M10) ✅

- `services/billing/` (`fany_billing`, port 8094).
  - `GET /billing/subscription`, `POST /billing/{checkout,portal}`,
    `GET /billing/history`, `POST /billing/webhooks/stripe`.
  - Admin: `GET /admin/billing/accounts`, `PUT /admin/billing/tiers/{name}`,
    `POST /admin/billing/refund`.
  - `MockStripeClient` (hermetic) + `LiveStripeClient` (production) behind
    `StripeClient` protocol; idempotency keys derived from org id.
  - Webhook dispatch: `invoice.paid` → credit allocation,
    `invoice.payment_failed` → `past_due` + notify,
    `customer.subscription.{updated,deleted}` → tier/status sync.
- MFA extends `services/auth`: `POST /auth/mfa/{enable,verify,disable,
  backup-codes}`, `POST /auth/login/mfa`. `TotpService` (RFC 6238),
  bcrypt-hashed single-use backup codes, AES-256-GCM encrypted secret at
  rest (`fany_auth.services.crypto`).
- SSO: `GET /auth/sso/{org_slug}{,/callback}`, `POST/PUT/DELETE
  /admin/sso`. `SamlService` + `OidcService`; SSO config encrypted at rest.
- `NotificationSink` protocol (§2.10) for billing → notification fan-out;
  `NullNotificationSink` hermetic default.
- Schema: `infra/init/billing_schema.sql` (`billing_accounts`,
  `billing_history`, `license_tiers` mirror).
- Tests: `tests/billing/{test_checkout,test_subscription,test_webhooks}.py`,
  `tests/auth/test_mfa.py`, `tests/auth/test_sso{,_robustness}.py`.

### AGENTS_17 — Teams (M11) ✅

- `services/teams/` (`fany_teams`, port 8095).
- Team CRUD, membership (member/lead), deal assignment, permission grants,
  closed permission vocabulary. BFF mirrors as `/bff/teams/*`.
- Roles: member / lead / admin with the §12.2 permission matrix.
- Schema: `infra/init/teams_schema.sql` (`teams`, `team_members`,
  `permissions`, `role_permissions`, `team_permissions`, + `deals.team_id`).
- Tests: `tests/teams/{test_teams,test_members,test_permissions,
  test_deals}.py`.

### AGENTS_18 — Integrations (M11) ✅

- `services/integrations/` (`fany_integrations`, port 8096).
- Webhook CRUD + deliveries + test, data-room connections + sync + document
  import, API-key CRUD + usage. Public API surface `/api/v1/*` behind
  API-key middleware (`Authorization: Bearer fany_...`).
- Providers: Datasite, Intralinks, Ansarada, Google Drive, SharePoint
  (mock by default).
- Webhook delivery with HMAC signature (`X-Fany-Signature`) + retry/backoff.
- Schema: `infra/init/integrations_schema.sql` (`webhooks`,
  `webhook_deliveries`, `data_room_connections`, `data_room_documents`,
  `api_keys`, `api_key_usage`).
- Tests: `tests/integrations/{test_webhooks,test_datarooms,
  test_api_keys}.py`.

### AGENTS_19 — White-label (M12) ✅

- `services/branding/` (`fany_branding`, port 8097).
- Brand config CRUD + logo upload (light/dark), custom domains (DNS verify +
  TLS provision via ACME), email templates (custom override + default
  fallback + preview render).
- `BrandResolver.resolve_by_domain` — only `active` domains serve a brand.
- Hermetic ACME client short-circuits to `active` when no
  `ACME_ACCOUNT_KEY_PATH` (dev/tests).
- Schema: `infra/init/branding_schema.sql` (`brand_configurations`,
  `custom_domains`, `custom_email_templates`, `brand_assets`).
- Tests: `tests/branding/{test_branding,test_domains,test_resolver,
  test_templates}.py`.
- Doc: `docs/custom_domains.md` covers the DNS/TLS/routing contract.

## 4. Portal BFF wiring

`services/portal/src/fany_portal/api/app.py` registers BFF routes for every
new surface (counted via `@app.{get,post,put,delete,patch}`):

- `/bff/dashboard/{summary,pipeline,recent-analyses,usage}` (AGENTS_12)
- `/bff/settings` + `/bff/settings/{notifications,analysis,exports,appearance}` (AGENTS_13)
- `/bff/admin/{users,organizations,licenses,features,audit-logs,system/*}` (AGENTS_14)
- `/bff/billing/*` + `/bff/admin/billing/*` (AGENTS_16)
- `/bff/teams/*` (AGENTS_17)
- `/bff/integrations/{webhooks,data-rooms,api-keys}/*` (AGENTS_18)
- `/bff/branding/*` + `/bff/branding/{domains,email-templates}/*` (AGENTS_19)

All BFF routes resolve the `Principal` from the bearer token and forward
principal-scoped headers (`X-Principal-Id`, `X-Client-Id`, `X-User-Id`,
`X-User-Role`, `X-User-Org`) server-side — the browser never supplies them.
`httpx.HTTPStatusError` handler maps upstream 4xx/5xx to matching statuses
(degrade-don't-crash). Upstream clients for all 8 new services exist in
`services/portal/src/fany_portal/clients.py`.

## 5. Infra + workspace

- `pyproject.toml` `[tool.uv.workspace]` lists all 8 new members; `[tool.uv.sources]`
  wires them as workspace packages.
- `infra/docker-compose.yml` defines `dashboard`, `settings`, `admin`,
  `auth`, `billing`, `teams`, `integrations`, `branding` services with
  ports 8090–8097, healthchecks, `OTEL_SERVICE_NAME`, and the portal
  `depends_on` chain includes all 8.
- `infra/.env.example` documents every new env var
  (`*_PORT`, `*_BASE_URL`, `*_DATABASE_URL`, `AUTH_JWT_SECRET`,
  `BILLING_ENCRYPTION_KEY`, `MFA_ENCRYPTION_KEY`, `SSO_ENCRYPTION_KEY`,
  `GOOGLE_CLIENT_*`, `API_KEY_SALT`, …).
- `infra/init/*.sql` schemas present for auth, admin, settings, billing,
  teams, integrations, branding.
- `Makefile` has `*-smoke` targets for dashboard, settings, admin, auth,
  billing, teams, integrations, branding; `typecheck` runs `mypy --strict`
  on all 9 new service modules.

## 6. RBAC permission matrix (§7.2)

The §7.2 matrix is enforced:
- Analyst vs admin scoping via `require_role`/`require_admin` across
  `/bff/admin/*`, `/bff/billing/admin/*`, `/bff/teams` create/delete,
  `/bff/integrations` admin paths.
- Org isolation via `require_org_access` (admin bypasses).
- Settings: own-only (`X-User-Id` from token); admin can modify others via
  the admin surface.
- Audit logs: own vs all (admin-only `/bff/admin/audit-logs`).

## 7. Security considerations (§8)

- Argon2id password hashing (OWASP-recommended; supersedes spec's bcrypt).
- JWT 15-min access + 7-d single-use refresh; `decode_access_token` is the
  single verify seam.
- MFA secret + SSO config encrypted at rest (AES-256-GCM,
  `fany_auth.services.crypto`); backup codes bcrypt-hashed, single-use.
- `audit_logs` append-only in practice (no UPDATE/DELETE path in the admin
  service). 7-year retention is a policy/env concern, not enforced in code.
- Multi-tenant isolation via principal scoping headers; row-level security
  in postgres is the documented production upgrade (not in the hermetic
  in-memory store).

## 8. Spec divergences (acceptable)

- **Svelte → React**: AGENTS_13/16/17/18/19 specs reference `.svelte`
  files (`+page.svelte`, `*.svelte` components). The portal is React/TSX
  (established by AGENTS_10). Implementation correctly uses React/TSX
  consistently with the actual portal stack — the Svelte references in the
  specs are aspirational, not a contract.
- **Auth lib**: spec §9.1 suggests `python-jose` + `passlib[bcrypt]`;
  implementation uses `pyjwt` + `argon2-cffi`. Both are documented choices;
  the verify seam (`decode_access_token`) is stable for an RS256 upgrade.
- **Wave 8.5 naming**: EXEC.md labels Wave 8.5 "User Dashboard" but the plan
  assigns M8.5 to Auth (AGENTS_15) and M8.6 to Dashboard (AGENTS_12). The
  EXEC.md Wave 8.5 block actually describes AGENTS_12. Minor doc
  mislabel, not a code gap.

## 9. Documentation coverage

Present:
- `docs/auth.md` (AGENTS_15), `docs/billing_mfa.md` (AGENTS_16),
  `docs/custom_domains.md` (AGENTS_19), `docs/portal_auth.md` (BFF auth).
- `docs/architecture.md` slices for AGENTS_12 (§12), 13 (§13), 14 (§14),
  16 (AGENTS_16 section).
- `README.md` lists all services AGENTS_12–19 in the tree + roster.

Gaps (doc only, not code):
- `docs/architecture.md` has **no slice for AGENTS_15 (auth)**, **AGENTS_17
  (teams)**, **AGENTS_18 (integrations)**, or **AGENTS_19 (branding)** —
  though `docs/auth.md` and `docs/custom_domains.md` cover 15 and 19.
- `EXEC.md` only documents Wave 8.5 (Dashboard); waves for Auth, Settings,
  Admin, Billing, Teams, Integrations, White-label are not enumerated.
- `PLAN.md` §8 (post-MVP roadmap) still lists the *old* M10/M11/M12/M13
  (portfolio monitoring / data-room connectors / fine-tuned model /
  pricing) which now collide with the extended M10/M11/M12 in
  `PLAN_ADDITION_1.md` §16. Plan-level inconsistency, not a code gap.

## 10. Gap: §15 Notification System (M10) ⚠️

`PLAN_ADDITION_1.md` §15 specifies a standalone Notification System:
- `notification_preferences` + `notifications` tables (§15.1)
- 7 notification types (§15.2)
- `GET /notifications`, `POST /notifications/{id}/read`,
  `POST /notifications/read-all`, `GET /notifications/unread-count` (§15.3)

**Status: not implemented as a dedicated surface.**

What exists:
- Per-user notification *preferences* live in the settings service's
  `notifications` JSONB section (`PUT /settings/notifications`) — but this
  is preference toggles, not the notification inbox/queue from §15.
- The billing service has a `NotificationSink` protocol
  (`services/billing/src/fany_billing/services/notifications.py`) that
  best-effort emits `billing.payment_failed` + `credit.low` events;
  `NullNotificationSink` is the hermetic default and the file explicitly
  notes "a dedicated notifications service is the future upgrade."
- No `notifications` / `notification_preferences` tables in
  `infra/init/*.sql`.
- No `/notifications*` endpoints in any service or the BFF.
- No SPA notification inbox component.

The §15 feature is **not assigned to a specific AGENTS file** in the
extended roster (§17 lists AGENTS_12–19; none owns a notifications
service). It appears as a cross-cutting M10 concern partially covered by
the billing `NotificationSink` seam. To fully satisfy §15, a
`services/notifications` service (or an extension of settings/auth) plus
the §15.1 tables, §15.3 endpoints, and an SPA inbox would need to be added.

## 11. Conclusion

The eight new agents (AGENTS_12–19) are fully implemented, wired into the
portal BFF + infra + workspace, and verified green (unit tests, portal
Vitest, ruff, `mypy --strict`, TS build). The implementation honors the
plan's contracts (RBAC matrix, audit-trail bidirectional emission,
hermetic-by-default posture, principal scoping, degraded graceful
handling) and the spec divergences (React vs Svelte, Argon2 vs bcrypt,
pyjwt vs python-jose) are documented and consistent with the existing
portal stack.

The single material gap against `PLAN_ADDITION_1.md` is **§15 Notification
System**, which is unassigned to an agent and exists only as a fan-out seam
in billing. Documentation gaps (architecture slices for 15/17/18/19,
EXEC.md waves, PLAN.md §8 collision) are minor and do not affect runtime.

Recommended next step: decide whether §15 is in scope for the current
milestone (in which case a `services/notifications` owner + the §15.1
tables + §15.3 endpoints + SPA inbox should be added) or explicitly
deferred (in which case `PLAN_ADDITION_1.md` §15 should be annotated as
"future seam, partially covered by billing NotificationSink").
