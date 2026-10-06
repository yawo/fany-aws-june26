# AGENTS_12 — User Dashboard (M8.6)

> Depends on: `AGENTS_10` (portal BFF + SPA shell, auth, upstream clients), `AGENTS_01` (deals + documents + coverage), `AGENTS_05` (runs), `AGENTS_07` (models), `AGENTS_08` (audit/feedback), `AGENTS_09` (output packs), `AGENTS_00`.
> PRD / `PLAN_ADDITION_1.md` §5.1: "Central hub for PE analysts to track their deal pipeline and access recent work." This agent owns the dashboard data-aggregation API + the React view surfaced in the portal.

## Goal

A dashboard that aggregates a principal's deal pipeline, recent analyses, and
usage stats in one screen, backed by a thin aggregation service that fans out
to the existing internal services (ingestion, agents, models, audit, output)
and never duplicates their data. The browser-facing surface is the portal SPA
plus `/bff/dashboard/*` routes on the portal BFF.

## Scope

**In**
- `services/dashboard/` — a FastAPI aggregation service:
  - `GET /dashboard/summary?principal=...` — hero stats (deals total, active, completed this quarter, credits used/remaining).
  - `GET /dashboard/pipeline?principal=...` — deal pipeline grouped by status (`pending` | `in_progress` | `completed`), each card carrying company/client id, status, last activity ts, and the latest run's EBITDA-adjustment delta %.
  - `GET /dashboard/recent-analyses?principal=...&limit=10` — last N runs with company, date, signal (`Proceed`/`Proceed with caution`/`Do not proceed`), one-page PDF link.
  - `GET /dashboard/usage?principal=...` — credit consumption for the quarter (deals run vs. license tier allowance) + license tier.
  - The service is a pure aggregator: it calls AGENTS_01 (`/documents`, `/documents/{deal_id}/coverage`), AGENTS_05 (`/agents/runs`), AGENTS_08 (`/audit/events`), AGENTS_09 (one-page pack URL) and composes them. It owns no database state of its own beyond an optional Redis summary cache (PLAN §9.3: 5-min TTL, invalidated on deal status change).
- Portal BFF additions (`services/portal`): auth-aware `/bff/dashboard/*` wrappers around the dashboard service, deal-scoped to the principal like every other `/bff/*` route.
- SPA additions (`portal/src/components/Dashboard.tsx` + a `/dashboard` route): deal-pipeline widget, recent-analyses widget, usage widget, quick actions (New Deal, Upload Document, Export All Analyses). Portfolio-snapshots widget is a placeholder until M10.
- Aggregation is robust to partial upstream outages: a missing upstream returns a `degraded` sub-shape rather than 500 (mirrors the `NullAuditBus` / hermetic-by-default posture used elsewhere).

**Out**
- Portfolio monitoring / covenant tracking (M10 — `PLAN.md` §8; the data model supports recurring snapshots from today, but the dashboard only renders current state).
- Auth & RBAC internals (`AGENTS_15`; v1 reuses the portal's signed-token principal for scoping).
- Billing internals (`AGENTS_16`; v1 reads license tier + credits from the ingestion `deals` table + an env-declared tier, with a clear seam for AGENTS_16 to replace).
- Settings page (`AGENTS_13`), admin panel (`AGENTS_14`).

## Dependencies

- `AGENTS_10` portal BFF (`Principal`, `_principal` dependency, upstream clients) and SPA shell (tab/route host, toast, polling hook).
- `AGENTS_01` ingestion: `deals` table (`status`, `completed_at`, `client_id`), `GET /documents?deal_id=`, `GET /documents/{deal_id}/coverage`.
- `AGENTS_05` agents: `GET /agents/runs` (most recent run + `adjusted_financials` + `confidence` + `status` + signal derivation).
- `AGENTS_08` audit: `GET /audit/events?deal_id=` for last-activity timestamps.
- `AGENTS_09` output: one-page PDF URL per deal (`POST /output/pack` → `one_page_pdf_url`, cached).
- `AGENTS_00` for `fany-obs` (health/ready + LLM cost tracker — the dashboard makes no LLM calls itself, but reuses the health app so it looks like every other fany service).

## Contracts you publish

- `GET /dashboard/summary` →
  `{principal_id, deals_total, active, completed, credits_used, credits_remaining, license_tier, generated_at, degraded: []}`.
- `GET /dashboard/pipeline` →
  `{principal_id, columns: [{status, deals: [{deal_id, client_id, company, last_activity, ebitda_delta_pct, latest_run_id, latest_signal}]}], generated_at, degraded: []}`.
- `GET /dashboard/recent-analyses` →
  `{principal_id, analyses: [{deal_id, client_id, company, run_id, finished_at, signal, confidence, one_page_pdf_url}], generated_at, degraded: []}`.
- `GET /dashboard/usage` →
  `{principal_id, license_tier, deals_this_quarter, deals_included, overage_deals, credits_used, credits_remaining, generated_at, degraded: []}`.
- BFF mirrors each as `/bff/dashboard/{summary,pipeline,recent-analyses,usage}` (auth-required, principal-scoped).

## Implementation notes

- The dashboard service never trusts a browser; the portal BFF resolves the
  `Principal` and passes `principal_id` + `client_id` to the dashboard service
  as server-side headers (`X-Principal-Id`, `X-Client-Id`), exactly as the
  BFF already scopes ingestion/uploads. The dashboard service itself is not
  exposed on the host network; only the BFF is.
- License tier + credit allowance come from env (`FANY_LICENSE_TIER`,
  `FANY_LICENSE_DEALS_INCLUDED`) so v1 works without AGENTS_16. The seam is the
  `LicenseSource` protocol; AGENTS_16 swaps in a Stripe-backed implementation.
- Pipeline grouping reuses the ingestion `deals.status` enum (`pending` /
  `in_progress` / `completed`) so the dashboard never invents a second status
  vocabulary.
- EBITDA-adjustment delta % is derived from each run's `AdjustedFinancials`
  (`adjusted.ebitda` vs `reported.ebitda`); absent values render `null` rather
  than `0` (the dashboard must never imply a number it cannot defend).
- Recent-analyses signal reuses `fany_output.contracts.signal_for` so the
  dashboard and the one-page PDF never disagree on signal.
- All upstream fan-outs are parallel `httpx` calls with per-call timeouts; the
  `degraded[]` array lists any upstream that failed so the UI can badge it.
- Summary cache: optional Redis cache keyed by `principal_id` with a 5-min TTL,
  invalidated by a `deal.status_changed` event (published by ingestion when a
  deal transitions). When Redis is unavailable the service runs uncached
  (hermetic tests pass without it).

## Success criteria

- An authenticated principal sees their deal pipeline grouped by status, with
  last-activity + EBITDA-adjustment delta % on each card, within 1s on a fixture.
- Recent-analyses lists the last 10 runs with company, date, signal, and a
  working one-page PDF link (opens in-portal).
- Usage widget shows deals-this-quarter vs. license allowance; an overage is
  surfaced when `deals_this_quarter > deals_included`.
- A principal scoped to one deal only sees that deal in every widget (the BFF
  scoping already enforced by AGENTS_10 applies here too).
- When one upstream is down, the affected widget renders `degraded` and the
  rest render normally (no 500 to the browser).
- Unauthenticated `/bff/dashboard/*` returns 401; cross-principal access is
  impossible because the BFF scopes from the token (no `principal_id` query
  param is honoured from the browser).

## Tests

- `tests/dashboard/test_summary.py`: hero stats from a fixture fan-out (deals total, active, completed, credits).
- `tests/dashboard/test_pipeline.py`: deals grouped by `pending`/`in_progress`/`completed`; each card has last-activity + ebitda delta %.
- `tests/dashboard/test_recent_analyses.py`: last N runs ordered by `finished_at` desc; signal derived via `signal_for`; one-page URL present.
- `tests/dashboard/test_usage.py`: deals-this-quarter vs. license allowance; overage flagged.
- `tests/dashboard/test_degraded.py`: one upstream 503 → that sub-shape is `degraded`, others still render; no 500.
- `tests/dashboard/test_scoping.py`: principal scoped to one deal only sees that deal.
- `tests/portal/test_dashboard_bff.py`: `/bff/dashboard/*` returns 401 without token; returns 200 with; cross-principal data absent.
- `portal/src/components/Dashboard.test.tsx`: renders pipeline + recent + usage from a mocked BFF; "New Deal" quick action navigates.

## Definition of done

Dashboard service + BFF routes + SPA view render a principal's pipeline,
recent analyses, and usage behind the portal's existing auth, with degraded
graceful handling and hermetic tests green — satisfying `PLAN_ADDITION_1.md`
M8.6 ("User sees their deal pipeline, recent analyses, and usage stats").
