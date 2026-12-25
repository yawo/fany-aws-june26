# Due Diligence Skills Integration Plan

**Audience:** Codex Luna implementing the work in this repository

**Goal:** Integrate the five playbooks in `research/skills/` into Fany's existing product flow, preserving current API behavior and keeping all financial arithmetic deterministic and traceable.

**Status:** Implementation plan; no code changes are included in this document.
**Baseline:** re-verified against the code at commit `a9116ff` (2026-12-25, see `report.md`); corrections applied inline in §2, §4.1, and Milestones 0, 2, 3, 4, 6, and 12.

## 1. Product and implementation decision

Fany is a rules-based adjusted-financials engine for European mid-market PE. The five skills map to real adjacent work, but they are not currently runtime capabilities. No code references the skill directory. Implement them as structured workstreams around the existing analysis pipeline, not by loading markdown files as unrestricted prompts and not by replacing the accounting specialists or model calculations.

Deliver in this order:

1. **Foundation and FDD workflow contract** — stable run context, workstream selection, stage status and backward compatibility.
2. **Financial DD findings** — turn current adjustments/flags and future DD analysis into a sourced, reviewable finding register.
3. **Data-room readiness** — inventory, provenance, deterministic tie-outs, exceptions and gating.
4. **Report integration and LBO input provenance** — use the existing report and model services.
5. **Commercial DD** — optional evidence and driver case.
6. **SPA financial mechanics** — optional counsel-facing issue/protection register.

Keep `screening` and existing `full` run behavior unchanged. Introduce a separate `diligence` request object; **do not repurpose the existing `mode` field**, which controls screening/full billing and execution policy.

## 2. Current flow and confirmed boundaries

### Runtime flow

1. `services/portal/src/fany_portal/api/app.py` exposes deal-scoped upload, run, progress, evidence, audit, model, and report endpoints. It resolves user analysis defaults and merges them into the `/bff/agents/run` body. `services/portal/src/fany_portal/clients.py` forwards requests to internal services.
2. `services/ingestion/src/fany_ingestion/registry.py` creates/validates deals, encrypts raw uploads, deduplicates by SHA-256 per deal, records classification, and updates the document checklist. `services/ingestion/src/fany_ingestion/models.py` currently classifies a small set of document kinds. Checklist `received` means a file arrived; it does not mean extraction or financial tie-out passed.
3. Extraction emits financial entities in `services/graph/src/fany_graph/extraction/models.py`, including `ExtractedLineItem`, `ExtractedFootnote`, `ExtractedDisclosure`, `ExtractedManagementStatement`, and `ExtractedExternalSignal`, each carrying a `Provenance` record (`source_document_ulid`, `page`, optional `bbox`). Graph storage, IFRS normalization, and cross-document linking live in `services/graph`.
4. `services/agents/src/fany_agents/api/app.py` validates `RunRequest`, handles screening policy, invokes `AgentsRunner`, records versions and run outputs, and serves `/agents/run`. The portal's `/bff/agents/run` is currently synchronous from the caller's perspective.
5. `services/agents/src/fany_agents/harness/runner.py` loads a deal graph slice and rule outputs, rejects a run with no extracted financial line items, then invokes `RouterGraph`. The router plans and dispatches revenue, expense, working-capital, balance-sheet and management specialists, aggregates confidence, and finalizes `AdjustedFinancials`.
6. `packages/fany-config/src/fany_config/adjusted_financials.py` is the canonical accounting result. Its adjustments and flags have ULIDs, rule/agent provenance, source refs, confidence and recurrence metadata. It must remain the sole source of adjusted EBITDA; diligence narrative must not mutate it.
7. `services/models/src/fany_models/api/app.py` and `runners.py` load `AdjustedFinancials` and run the existing DCF/LBO engines. Do not add a parallel LBO calculation path.
8. `services/output/src/fany_output/contracts.py` and `pack_service.py` assemble cited PDF/Excel/report outputs. The portal exposes report downloads and trace/evidence routes.

### Existing persistence and workflow details that affect implementation

- Agent runs are represented by `RunState` in `services/agents/src/fany_agents/harness/state.py`. The Postgres backend stores `RunState.to_dict()` in `agent_runs.payload` (`infra/init/agents_schema.sql`); only fields included by `to_dict()` survive restart — currently `run_id`, `deal_id`, `status`, `started_at`, `finished_at`, `dispatched`, `failed_agents`, `results_count`, `adjusted_financials`, `confidence`, `transitions`. `graph_slice`, `rule_adjustments`, `rule_flags`, `plan`, and `results` are not persisted. New diligence data (request snapshot and result) must be added to `to_dict()` explicitly and must not live only in an in-memory attribute.
- Run progress has its own stage tracker/progress sink and already emits upstream stages and specialist events. Add diligence stages there or through the diligence response contract; do not invent a second incompatible progress system.
- Run version snapshots and diffs exist (`services/agents/src/fany_agents/versions.py`, `packages/fany-config/src/fany_config/analysis_version.py` and `analysis_diff.py`). Any new result affecting comparison must decide whether it belongs in version snapshots/diffs.
- Audit trail and trace resolution are in `services/audit`; every new reviewed finding, status change, override and generated report must be attributable to an actor/run and preserve source refs.
- Settings defaults are fetched by the BFF, but a historical run must snapshot the effective context. Later settings changes must not rewrite earlier analysis.
- Data-room connector models live in the repo-root package `deferred/integrations/src/fany_integrations` (own schema: `infra/init/integrations_schema.sql`); there is no `services/integrations` runtime service. This is connector management/import, not the normalized financial dataset and reconciliation engine. Avoid duplicating connector behavior.
- The output service already has request-list, screening, meeting-pack and report generators. Reuse those where contracts fit; do not add a new report service.
- `research/initial/duediligence/SKILL.md` duplicates the `financial-due-diligence` skill name. Before runtime prompt/catalog wiring, compare it and select one canonical source.

## 3. Non-negotiable implementation rules

1. Existing clients omitting `diligence` receive byte-for-byte compatible response fields and current `screening`/`full` semantics.
2. Skills are versioned workflow guidance with schemas and prerequisites. No runtime globbing/reading of arbitrary markdown as executable prompt content.
3. Deterministic code computes reconciliations, ratios, tie-outs, bridge values, model sensitivities and price effects. LLMs may classify or synthesize evidence, but cannot independently change calculated financial values.
4. Every factual finding points to an uploaded document/page or workbook/sheet/cell, an external source record, or is explicitly labeled assumption / not assessed. No uncited market facts.
5. Unavailable data produces a missing-item or `not_assessed` result. Never fill gaps with plausible values.
6. Low-confidence extraction/mapping, unexplained tie-out differences, disputed classifications and user overrides stay visible and reviewable.
7. External research must follow the CDD code-name and confidentiality rule. Do not send data-room content or the target's identity to external search providers.
8. Every mutation is deal-authorized, actor-attributed and audit logged. Apply existing tenant/deal scoping to all new endpoints.
9. Keep accounting `LineItem` graph nodes for reported financial data. Commercial evidence and SPA findings are separate typed records linked to financial entities where appropriate.
10. Use `source_refs` and audit/evidence resolution consistently. Keep original files immutable and encrypted.

## 4. Target contracts and workstream lifecycle

### 4.1 Request contract

Extend the existing run request additively with optional `diligence` fields; keep billing `mode` distinct:

```json
{
  "mode": "full",
  "diligence": {
    "workflow": "financial_dd",
    "workstreams": ["data_room", "financial_dd"],
    "context": {
      "perspective": "buy_side",
      "transaction_type": "acquisition",
      "currency": "EUR",
      "accounting_framework": "IFRS",
      "periods": ["FY2023", "FY2024", "LTM2025-09"],
      "deal_multiple": null,
      "enterprise_value": null,
      "materiality": {"amount": null, "percent_ebitda": 0.025},
      "investment_thesis": null
    }
  }
}
```

Initial accepted `workflow` values: `financial_dd`, `full_dd`; supported workstreams: `data_room`, `financial_dd`, `commercial_dd`, `lbo_review`, `spa_review`. Omitted `diligence` means legacy behavior. Unsupported workstream IDs return a validation error. Do not initially accept arbitrary custom prompt IDs.

These five request IDs are the canonical workstream catalog IDs (Milestone 3 must register exactly these, not a second ID set). Each maps to one skill source: `data_room` → `research/skills/data-room-ingestion` (skill `data-room-ingestion`), `financial_dd` → `financial-due-diligence`, `commercial_dd` → `commercial-due-diligence`, `lbo_review` → `lbo-modeling`, `spa_review` → `spa-financial-mechanics`.

Context should be a typed Pydantic model. Use enums for perspective, workflow and statuses. `deal_multiple` and `enterprise_value` are the valuation inputs consumed by the deterministic impact/materiality math (Milestone 4.4); when null, amount impacts stay `not_assessed`. Validate currency/period formats only as strictly as existing project conventions permit; avoid implementing broad money-format parsing inside this task.

### 4.2 Result contract

Add an optional `diligence` result to run state/response:

```text
DiligenceResult
  schema_version, workflow_version, selected_workstreams
  context_snapshot, stages[], findings[], open_items[]
  ingestion_assessment?, commercial_case?, model_assessment?, spa_issues?
```

Stage status enum: `pending`, `running`, `complete`, `partial`, `blocked`, `failed`, `skipped`. Each stage carries `stage_id`, status, timestamps, short reason, and evidence/result counts. Each workstream result records skill ID/version, prompt/template version when used, prerequisites, and outputs.

### 4.3 Shared evidence and finding contracts

Define these in a shared, dependency-light package (recommended: `packages/fany-config/src/fany_config/diligence.py`) so agents, portal, models and output can validate them without cross-service imports:

- `DiligenceSourceRef`: ID; kind (`document`, `external`, `assumption`, `system`); source document/audit ULID; page; sheet and cell/range; external URL/title/publisher/published/retrieved dates; extraction method; quote/hash; source grade; reviewer status.
- `DiligenceFinding`: stable ULID; deal/run IDs; category; title/description; metric; period/entity; amount/range and currency; source grade; confidence; status (`proposed`, `in_review`, `accepted`, `rejected`, `disputed`, `not_assessed`); price destination; rationale; source refs; related adjustment/flag ULIDs; reviewer and timestamps.
- `OpenItem`: stable ID; needed document/data/decision; why it matters; owner if known; blocking workstreams; status; related source/finding refs.
- `DiligenceStage`: stage ID/status/timestamps/reason/counts.

Keep source grade and conclusion confidence separate. CDD source grades are `S1`–`S4`; FDD support grades are `A`–`D`. Do not collapse them to one enum. FDD finding fields may carry both, with an explicit mapping only in report presentation.

### 4.4 Persistence decision

First vertical slice: persist the immutable generated `DiligenceResult` in `RunState`, include it in `to_dict()` and rehydration, and verify Postgres restart behavior. User review changes must be append-only audit events and must also persist. If the run payload is not suitable for safe review mutations or would exceed existing payload assumptions, add a diligence-owned table via the existing migration pattern instead of silently relying on in-memory state.

Before implementing editable findings, Codex must inspect Postgres schema/init and migration conventions and choose exactly one persistence design. Do not duplicate state across `agent_runs.payload` and a new table without a single documented source of truth.

## 5. Implementation milestones and commit-sized tasks

Each task should be one small commit that leaves the app working. Keep the listed tests in the same commit as behavior changes. Paths below are current likely touchpoints; Codex must re-check the live tree before editing and adjust paths when modules have moved.

### Milestone 0 — Canonicalize skill inputs and record baseline

**Deliverable:** one chosen FDD playbook source and a checked-in integration inventory.

1. Confirm exactly one canonical `financial-due-diligence` source exists. The historical duplicate `research/initial/duediligence/SKILL.md` was already removed in commit `a9116ff`; only the five `research/skills/*/SKILL.md` files remain, with unique `name:` frontmatter. Keep this as a verification plus loader-guard step (reject resolving two same-named skills) rather than a dedup task.
2. Add `research/skills/README.md` describing each skill's ID, version, owner scope, prerequisites, inputs/outputs, runtime status (`reference_only` initially), and confidentiality/external-research boundaries.
3. Record the current endpoint and service flow in that README or this plan: BFF upload/run → ingestion/graph/rules → agent router → AdjustedFinancials → models/output/audit.

**Acceptance:** one unambiguous canonical `financial-due-diligence` name; all five skills listed; no runtime behavior change.

### Milestone 1 — Shared diligence contracts

**Files:** `packages/fany-config/src/fany_config/diligence.py`, `packages/fany-config/src/fany_config/__init__.py`; tests in `tests/fany_config/` (inspect naming first).

1. Add enums and Pydantic models for request context, source refs, findings, open items, stages, workstream IDs and result envelope.
2. Add schema version and default values. Use ULID helpers from `fany_config.ids` and conventions in `adjusted_financials.py`.
3. Add validation for impossible states (e.g. accepted finding without a rationale; external source without URL/title; document ref without document ID; amount without currency when monetary).
4. Export public contracts from `fany_config` and add JSON round-trip tests.

**Acceptance:** models validate valid fixtures, reject invalid provenance/status combinations, serialize deterministically, and do not import service packages.

### Milestone 2 — Additive run request/result plumbing

**Files:** `services/agents/src/fany_agents/api/app.py`, `services/agents/src/fany_agents/harness/state.py`, `services/agents/src/fany_agents/harness/runner.py`, `services/portal/src/fany_portal/api/app.py`, `services/portal/src/fany_portal/clients.py`; tests `tests/agents/test_api.py`, `tests/agents/test_postgres_run_store.py`, portal BFF tests.

1. Add optional typed `diligence` request to `RunRequest`; reject unsupported workstream IDs. Preserve current request default and billing `mode` behavior.
2. Snapshot validated request context and selected workstreams into `RunState` before execution.
3. Add the optional diligence request snapshot and result to `RunState`, `to_dict()` (which currently persists only the eleven fields listed in §2), hydration and update methods. Preserve reads of old payloads where the fields are absent.
4. Extend `RunResponse` additively. Ensure GET run endpoints return the same optional field after completion/restart.
5. Pass the diligence request through BFF merged settings while preventing settings defaults from overwriting explicit run context. Keep all deal ACL checks.

**Acceptance:** existing tests for screening/full mode, upgrade credit, run response and BFF authorization pass; old JSON payload rehydrates; new diligence data survives Postgres restart integration test.

### Milestone 3 — Workstream catalog, planner, and stage lifecycle

**Files:** `services/agents/src/fany_agents/diligence/{__init__.py,catalog.py,planner.py,runner.py}` plus tests under `tests/agents/diligence/`.

1. Register the five stable workstream IDs from §4.1 (`data_room`, `financial_dd`, `commercial_dd`, `lbo_review`, `spa_review`) with versions, and record each entry's skill source slug (`data-room-ingestion`, `financial-due-diligence`, `commercial-due-diligence`, `lbo-modeling`, `spa-financial-mechanics`), source path, scope, prerequisites, output schema, external-data policy and rollout status in code.
2. Initial execution support: `data_room` readiness assessment and `financial_dd` synthesis only. Mark CDD/LBO/SPA `skipped` with reason `not_enabled_in_phase`, not complete or silently omitted.
3. Planner rules: no `diligence` request means no new work; `financial_dd` selects data room + FDD; `full_dd` selects those plus requested optional streams; prerequisites unavailable means `blocked` and an `OpenItem`.
4. Execute the planner after existing graph/rule inputs resolve and before final response synthesis. Do not change specialist routing or adjustment deduplication.
5. Emit stage transitions through the existing progress mechanism. Ensure failures yield a partial/failed diligence result without changing the existing agent run status semantics unless the financial computation itself fails.
6. Keep prompt assets out of the first implementation. The catalog is metadata and deterministic orchestration; prompts are added only with a specific validated output schema and prompt-injection controls.

**Acceptance:** table-driven planner tests cover omitted request, each workflow, optional stream, missing prerequisite, and invalid ID; retry yields stable stage IDs and no duplicate result records.

### Milestone 4 — Adapt current outputs into an FDD finding register

**Files:** `services/agents/src/fany_agents/diligence/financial_dd.py`, `runner.py`, shared contract module; tests under `tests/agents/diligence/` and existing bridge tests.

1. Convert existing `AdjustedFinancials.adjustments` and `.flags` into proposed findings, preserving adjustment/flag ULIDs, source refs, agent/rule IDs, confidence, period and amount. `AdjustmentLine` today carries `ulid`, `deal_id`, `line_item_ulid`, `delta_amount`, `rationale`, `confidence`, `ifrs_ref`, `rule_id`, `rule_version`, `agent_name`, `source_refs` (plain strings), `impact_estimate`, and `one_off`; `FlagLine` carries `ulid`, `deal_id`, `target_ulid`, `category`, `materiality`, `confidence`, `recommended_verification`, plus the same provenance fields.
2. Map known adjustment categories only when supported by structured fields or rule metadata — `AdjustmentLine` has no category field today (only `one_off` and `rule_id`/`rule_version`), so category defaults to `unclassified` unless rule metadata supplies one. Do not infer recurrence/category from rationale text.
3. Map flags to `monitor`/`not_assessed` destinations unless a structured rule explicitly specifies a price destination. Do not invent price impacts.
4. Add deterministic materiality calculation only when required inputs are supplied (`context.deal_multiple`, `context.enterprise_value`, `context.materiality`). Otherwise leave amount impact `not_assessed` with a concrete open item.
5. Produce initial conclusion status from evidence coverage, extraction/reconciliation state and current confidence, without introducing new investment recommendation heuristics.
6. Keep finding IDs stable across a resumed run: use source adjustment/flag ULID or a documented deterministic key. Never generate duplicate finding IDs on retry.

**Acceptance:** test mappings for adjustment, flag, duplicate/retry, missing multiple, missing source refs; assert AdjustedFinancials bridge is byte/value-equivalent before/after diligence mapping.

### Milestone 5 — Deal-scoped finding review and audit

**Files:** `services/portal/src/fany_portal/api/app.py`, portal clients, agent or audit API client as ownership dictates; inspect `services/audit` storage and actor conventions before choosing mutation owner. Tests `tests/portal/` and `tests/audit/`.

1. Add deal-scoped GET for diligence result/findings and PATCH review status for one finding. Validate actor access using existing `_deal_scoped` path.
2. Permit only status, reviewer note, and reviewer identity to change in the initial slice; immutable generated facts/amount/source refs cannot be overwritten by review PATCH.
3. Write an audit event containing prior status, new status, actor, finding ID, run ID and timestamp. Do not place confidential document excerpts into audit event payloads.
4. Persist reviewed state using the Milestone 2 persistence choice. GET after restart must show the review decision.
5. Make duplicate PATCH requests idempotent and ensure another tenant cannot read or modify the finding.

**Acceptance:** authorized read/update, unauthorized cross-deal 404/403 per current conventions, audit event assertion, persistence and idempotency tests.

### Milestone 6 — Data-room inventory and readiness (not yet financial extraction)

**Files:** `services/ingestion/src/fany_ingestion/models.py`, `registry.py`, `app.py`; existing ingestion migrations/schema; portal workspace/checklist; tests `tests/ingestion/` and portal coverage tests.

1. Extend inventory metadata additively: entity/perimeter, reporting period, currency, units, language, information status, version/superseded-by, reviewer-corrected document kind. Keep nulls valid for unknown metadata.
2. Add lifecycle states separate from checklist: `uploaded`, `classified`, `extracted`, `review_required`, `reconciled`, `failed`. Extend the existing `documents.status` column (currently a free string defaulting to `received`, with `extracted_at` and `classification_confidence` alongside); do not overload the `documents_checklist.status` enum (`missing`, `requested`, `received`, `not_applicable`), which describes expected-vs-received only.
3. Implement a readiness assessor that reads existing document rows/checklist and reports coverage by required document group, unknown classifications and missing periods. Use configurable templates keyed by engagement type; no account balances are inferred here.
4. Generate `OpenItem` request entries for missing/uncertain files and expose them through existing request-list endpoint where possible.
5. Preserve raw document bytes, encryption and content-hash idempotency. Metadata edits and lifecycle transitions are auditable.

**Acceptance:** uploaded ≠ reconciled invariant; unknown classification remains review-required; readiness detects missing periods; current upload idempotency/checklist tests continue to pass.

### Milestone 7 — Deterministic reconciliation engine

**Decision gate:** Before this milestone, choose whether normalized tabular data is owned by ingestion or a diligence service. Recommended: ingestion owns derived extraction artifacts and provenance; a new `services/diligence` (if needed) owns mapping, schedules, tie-outs and findings. Keep agents service focused on orchestration/synthesis.

**Initial scope:** implement only data formats and checks supported by existing parsers/fixtures. Do not claim PDF/Excel support for all file types until adapter behavior exists.

1. Define normalized record contracts for trial balance and monthly P&L/BS with source cell ranges. Add a parser for one supported workbook shape as a vertical slice.
2. Add versioned chart-of-account mapping record and deterministic mapping rules. Low-confidence/unmapped rows go to review queue ordered by absolute amount.
3. Implement trial-balance debit/credit and balance-sheet equation tie-outs first; then monthly-to-annual and ageing/debt/cash tie-outs when their source schemas exist.
4. Store check input refs, tolerance, computed difference, pass/fail, and exceptions. Never silently sign-flip, rescale or reclassify.
5. Emit readiness reliability `high|partial|low` from completed check coverage and unresolved material exceptions; document formula and version it.
6. Gate FDD conclusion and model input readiness on reliability; `low` must label downstream results conditional and name missing records.

**Acceptance:** fixtures include balanced, unbalanced, scale error, sign ambiguity, missing period and duplicate workbook; expected checks are independently calculated in tests; failed check never modifies normalized source records.

### Milestone 8 — Report integration

**Files:** `services/output/src/fany_output/contracts.py`, `pack_service.py`, `generators.py`, portal output API/client and output tests.

1. Add optional `DiligenceSection` to `OutputContext` with workflow status, reliability, top findings, open items and finding citations.
2. Populate the section from a diligence result loader; output generation must still succeed for legacy runs with no diligence object.
3. Render only reviewed/eligible claims as conclusions; proposed claims visibly labeled. Every numeric value must have a citation or be labeled assumption.
4. Include skill/workflow version and as-of date in report metadata. Keep template version bump rules.
5. Reuse current request-list and coverage output; avoid duplicate inventory tables.

**Acceptance:** old report fixtures render unchanged; diligence report fixture shows citations/status; citation tests resolve every displayed numeric claim.

### Milestone 9 — LBO review using existing model engine

**Files:** `services/models/src/fany_models/{api/app.py,runners.py,lbo.py,assumptions.py}`, portal model client, output contracts; tests `tests/models/` and `tests/output/`.

1. Introduce a provenance envelope for model assumptions: value, source finding/document ref or assumption label, evidence grade, case, and override history.
2. Map reviewed adjusted EBITDA and net debt/NWC/capex schedules into the current model request. Do not change existing calculations in the first mapping commit.
3. Add named cases and target return hurdle only when provided. Explicitly label sponsor/lender assumptions; missing inputs stay missing rather than defaulting to seller numbers.
4. Add missing integrity checks around the existing model based on the playbook (sources=uses, minimum cash/revolver, nonnegative debt, basis consistency); return check results with model output.
5. Add sensitivity outputs only where the existing model can compute them reproducibly. Keep outputs cited and Excel export aligned.

**Acceptance:** current DCF/LBO API tests pass; provenance round-trips through JSON/Excel; missing diligence input is visible; checks detect intentionally broken fixture assumptions.

### Milestone 10 — Commercial DD workstream

**Files:** new contracts in shared diligence module; preferably new workstream module under `services/agents/src/fany_agents/diligence/`; optional evidence provider integration only after approval/configuration; tests under `tests/agents/diligence/`.

1. Add plan-driver records linked to revenue/retention data already extracted; include management assumption, historical back-test, evidence, status, and forecast case.
2. Add external market claim record with S1–S4 source grade, date, geography, definition, URL/title and retrieval timestamp. Do not claim the app performed a market search until a provider is configured and an audit record exists.
3. Add a customer reference/call plan and results schema; store segment/sample method and coded evidence only when user-supplied. Never fabricate call evidence or customer identifiers.
4. Separate market size from target revenue and show bottom-up inputs/range. Unsupported drivers remain unsupported.
5. Feed only reviewed commercial cases into FDD/LBO; otherwise report CDD as blocked/not assessed.

**Acceptance:** no external provider configured → deterministic blocked state and request list; evidence source/date validation; no target identity included in generated external query payload tests.

### Milestone 11 — SPA financial mechanics workstream

**Files:** shared contract module; new workstream module; output report integration; tests under `tests/agents/diligence/` and `tests/output/`.

1. Require side, governing jurisdiction, price mechanism, client priorities, and SPA/term sheet source refs. If absent, return a term-sheet-level checklist with open inputs, not document review claims.
2. Generate issue records only from accepted/ reviewed FDD findings: definition, amount/range, evidence, seller/buyer position, mechanism, priority, and counsel question.
3. Add deterministic double-count checks for net debt vs NWC categories and require explicit currency/period.
4. Label generated output as negotiation support for counsel, not legal advice. Do not assert jurisdiction market practice without dated source or counsel input.

**Acceptance:** no SPA supplied is clearly reported; each issue links to a finding; known/unquantified/unknown findings route to price/indemnity/warranty/open question as structured; no legal-opinion language in output.

### Milestone 12 — Rollout and skill runtime versioning

1. Keep all optional workstreams behind the existing `fany_config.settings.Settings` env-driven configuration (pydantic-settings, validated at boot) until evaluation passes.
2. Package prompt templates only after each workstream has stable input/output contracts. Store prompt version and source skill version in every result.
3. Add organization-level enablement and usage/billing decisions separately; do not make `workstream` affect existing screening/full billable product until intentionally specified.
4. Add operational metrics for stage duration, blocked/partial rates, evidence coverage, and review overrides without recording source excerpts.
5. Document operator configuration, migrations, rollback and supported source formats.

## 6. Per-commit workflow for Codex Luna

For every task above:

1. Re-run `graphify query` for the targeted code relationship before raw browsing; use graph results to locate exact functions and callers.
2. Read repository `AGENTS.md` and the relevant service/package instructions. Respect current ownership boundaries and do not refactor unrelated code.
3. Inspect existing contracts/tests/migrations before editing. Add the smallest external-behavior test that captures the acceptance criterion.
4. Implement one task, run focused tests, then run relevant lint/type checks when configured. Do not start the next task with a failing focused suite.
5. Run `graphify update .` after code changes per repository instructions. Review the graph output diff as generated output, not by hand editing it.
6. Report changed files, behavior, test commands/results, migrations/config needed, and remaining blocked work. Do not claim an optional skill is integrated if it is only cataloged or marked skipped.

## 7. Test map and evaluation fixtures

Use the existing test organization; inspect the exact test command/config before implementation. At minimum:

- Shared contract tests: JSON serialization, enum validation, source-ref requirements and schema-version compatibility.
- Agent API tests: old payload compatibility, new request validation, persisted result, omitted-workstream behavior, stage failures, retries and stable finding IDs.
- Run-store tests: legacy payload hydration and diligence result after Postgres restart (infra gated like `tests/agents/test_postgres_run_store.py`).
- Portal tests: tenant/deal authorization on all new endpoints and BFF context merge behavior.
- Ingestion tests: encryption/hash idempotency unchanged, metadata correction audited, received/extracted/reconciled states distinct.
- Reconciliation tests: hand-calculated positive/negative fixtures with explicit tolerances and exceptions.
- Audit/report tests: every accepted numeric item traceable; legacy report generation remains valid without diligence result.
- Model tests: input provenance, assumptions, integrity checks, scenario calculations and export parity.
- Commercial/SPA tests: blocked/missing-input behavior, source freshness and counsel-facing labels.

Use `docs/demo/wirecard_real_result.md`/`make demo-real` as a real-document regression only for claims it actually verifies. Add synthetic/anonymized fixtures for every new structure; do not represent synthetic results as evidence of real-world extraction accuracy.

## 8. Scope exclusions for initial implementation

- No rewrite of the document extractor, financial graph, router, rules DSL, `AdjustedFinancials`, DCF or LBO engine.
- No automatic changes to rules releases from LLM output; use existing practitioner feedback/release process.
- No unsolicited external web research, expert-network contact, or calls/surveys.
- No storage of raw customer call notes or external research in the accounting line-item graph.
- No legal advice, definitive legal drafting, or autonomous SPA position approval.
- No claims that all Excel/PDF data-room types are normalized until supported adapters and tie-out fixtures exist.
- No default financial-DD recommendation based solely on confidence score or current report heuristics.

## 9. Definition of done

The initial integrated release is done when:

1. A legacy run is unchanged when `diligence` is omitted.
2. A `financial_dd` run returns a persisted, versioned result with explicit stage statuses and findings derived from existing adjustments/flags.
3. Findings have stable IDs, clear source references, review status, and audit history.
4. Data-room readiness distinguishes received, extracted, reviewed and reconciled; missing inputs become open items.
5. Deterministic tie-outs can fail transparently and block unsupported downstream claims.
6. Report output consumes diligence results and citations while remaining backward compatible.
7. Existing LBO engine can consume reviewed diligence inputs with provenance and visible integrity checks.
8. Commercial and SPA workstreams are explicitly either implemented with their prerequisites or returned as blocked/not assessed; never silently represented as complete.
9. Focused, regression, authorization and persistence tests pass; deployment/migration/rollback instructions are documented.

## 10. First implementation slice

Codex Luna should begin with **Milestones 0–4 only**, in commit-sized changes. This creates a compatible, persistent FDD result and finding register from data Fany already produces. Stop at that boundary, summarize the concrete behavior and tests, then proceed to data-room normalization and review UI. Do not start the commercial or SPA workstreams before the core result contract, persistence, provenance and audit behavior are in place.
