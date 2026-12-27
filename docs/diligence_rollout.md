# Due-diligence rollout & operator guide (DD_SKILL_PLAN M12)

Status: milestones 0–12 implemented. All five workstreams
(`data_room`, `financial_dd`, `commercial_dd`, `lbo_review`, `spa_review`)
are deterministic code — **no prompt templates are packaged yet**
(`prompt_template_version = "none-deterministic-1.0"` in every result,
alongside skill version and workflow version for audit/replay).

## Feature flags (safe defaults)

Optional workstreams stay behind env-driven `Settings` configuration
(pydantic-settings, validated at boot) until evaluation passes:

| Env var | Default | Meaning |
|---|---|---|
| `FANY_DILIGENCE_ENABLED_WORKSTREAMS` | `data_room,financial_dd` | Comma-separated enabled workstreams. Unknown IDs are dropped (fail-closed); empty/invalid falls back to the base pair. Disabled workstreams report `skipped / feature_flag_disabled`, never silently omitted. |
| `FANY_DILIGENCE_EXTERNAL_RESEARCH_ENABLED` | `false` | External research master switch. Keep off until a provider is configured **and** an audit record path exists. |
| `FANY_DILIGENCE_EXTERNAL_RESEARCH_PROVIDER` | _(empty)_ | Provider name once configured. Queries may carry the target **code name only** — never target identity or data-room content. |

Enable example (after evaluation): 
`FANY_DILIGENCE_ENABLED_WORKSTREAMS=data_room,financial_dd,lbo_review,commercial_dd,spa_review`

**Rollback / disable:** set the env var back to `data_room,financial_dd`
(or unset it) and restart the agents service. No data migration is needed
to disable: persisted diligence results remain readable, legacy
screening/full runs are unaffected.

## Billing / organisation enablement

Deliberately separate decisions, **not** implemented here: usage/billing
continues to derive from the existing `screening`/`full` `mode` only.
Selecting diligence workstreams does not change price. Organisation-level
enablement and any diligence pricing must be specified and shipped
separately before charging for optional workstreams.

## Supported source formats

- Financial statements: PDF extraction with page provenance (existing
  ingestion), adjusted-financials bridge as the EBITDA source of truth.
- Workbooks: **`.xlsx` only, one declared shape** (trial balance and/or
  monthly P&L/BS with declared currency + scale) for deterministic
  reconciliation. `.xls`/`.xlsm`/other layouts produce review exceptions,
  never guesses. No EUR/scale defaults, no sign flips, no rescaling.
- Commercial/SPA evidence: typed user-supplied records only (see
  `CommercialInputs` / `SpaInputs` contracts). No external provider is
  configured by default; no customer call evidence is generated.

## Migrations

- Alembic `008` (data-room inventory columns, M6) must be applied
  manually on existing deployments: `alembic upgrade head` in the
  ingestion service environment. Nothing auto-runs migrations at boot.
  Fresh installs get the columns from init schema.
- Rollback of the schema change is a manual Alembic downgrade; the
  columns are nullable/additive, so code rollback without schema
  rollback is safe.
- Postgres restart/rehydration paths remain **infra-gated and unverified**
  locally (see checklist); verify against a real Postgres before relying
  on review-after-restart in production.

## Secrets

No new secrets are introduced by the diligence workstreams. Existing
service secrets stay in each service's environment settings — never in
the repo, never in chat. External-research provider credentials, when a
provider is eventually configured, belong in the same env-settings path.

## Metrics

`summarize_diligence_metrics` (agents diligence package) aggregates
persisted results into stage-duration averages, blocked/partial/skipped
rates, evidence coverage and review-override counts. Counts/rates only —
no source excerpts, titles or amounts — safe for logs and dashboards.

## Manual steps for the operator (not automated)

1. Add `services/diligence` to the mypy list in `.github/workflows/ci.yml`
   (the GitHub App used by the agent has no workflows permission), or
   grant that permission. The Makefile typecheck already includes it.
2. Run Alembic `008` upgrade on existing deployments (above).
3. Decide organisation enablement + diligence pricing before charging.
4. §13 evaluation done (PR #14) and §14 decision recorded 2026-12-27:
   **GO WITH FOLLOW-UP, opt-in only** — see
   [diligence_release_decision.md](diligence_release_decision.md) for
   the evidence, follow-up register, exact opt-in activation/rollback
   procedure, and default-on criteria. Defaults stay
   `data_room,financial_dd` until a new recorded decision.
