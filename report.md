# DD Skill Plan — Code Verification Report

Pre-implementation verification of `DD_SKILL_PLAN.md` and `DD_SKILL_PLAN_CHECKLIST.md` against the codebase.

## Verification record

| Field | Value |
|---|---|
| Commit / branch | `a9116ff` (HEAD, "plan DD skills and added graphify", 2026-12-01); working tree clean |
| Reviewer | OpenCode agent (GLM-5.3-Flash), static verification |
| Date | 2026-12-25 |
| Milestones in scope | All 13 milestones reviewed for correctness and implementability; none implemented yet |
| Test environment | Static inspection only — no test suites executed. Infra-gated suites (`REQUIRES_INFRA=1`) referenced but not run |
| Known skips | All three parallel verification agents timed out; their entire scope was re-verified directly. `services/audit` actor-attribution internals verified structurally only (module layout confirmed) |

## Verdict

**Sound and build-ready after the corrections applied in this pass.** The plan's model of the runtime flow, persistence boundaries, and service ownership matches the code. Every file path in the milestone maps exists (one stale reference corrected), every test file the plan and checklist name exists, and the non-negotiable rules are consistent with how the code actually works.

Four factual corrections and two contract gaps were fixed in `DD_SKILL_PLAN.md`; two annotations were added to `DD_SKILL_PLAN_CHECKLIST.md`.

## Verified claims

### Runtime flow (plan §2)

| Claim | Verdict | Evidence |
|---|---|---|
| `RunRequest` validated in agents API; `mode` controls screening/full policy + billing | ✅ | `services/agents/src/fany_agents/api/app.py:67,87-89` (`mode` default `"full"`, `'screening' \| 'full'`, AGENTS_24) |
| No existing `diligence`/`workstream` fields or skill-directory references in runtime code | ✅ | grep over `services/`, `packages/` — only LLM prompt wording in `fany_output/generators.py:225`, `fany_graph/qa.py:142` |
| Upgrade-credit behavior and tests exist | ✅ | `api/app.py:347-362` (AGENTS_24 credit note), `tests/agents/test_screening_run.py:64`, `tests/portal/test_bff_models_gate.py:23` |
| `RunState` persisted via `to_dict()` in `agent_runs.payload`; only `to_dict()` fields survive restart | ✅ | `harness/state.py:25-62` (`to_dict` persists 11 fields; `graph_slice`, `rule_adjustments`, `rule_flags`, `plan`, `results` are NOT persisted); DDL `infra/init/agents_schema.sql:12` |
| Progress sink exists and emits stages/specialist events | ✅ | `api/app.py:363-366` (`_progress_sink`, AGENTS_23), `harness/runner.py:80-175`, `ProgressTracker` in `versions.py:300` |
| Version snapshots/diffs exist | ✅ | `versions.py:39` (`VersionStore`), `:160` (`PostgresVersionStore`); `fany_config/analysis_version.py`, `analysis_diff.py` |
| Portal `_deal_scoped` ACL with 403 convention | ✅ | `services/portal/src/fany_portal/api/app.py:456-458`, cross-deal 403 convention at `:14` |
| `/bff/agents/run` synchronous; GET run endpoints exist | ✅ | `api/app.py:714-733` (POST, 201), `:734` GET run, `:758` list runs |
| BFF merges user analysis defaults into run body | ✅ | `api/app.py:420-428,721-728` (AGENTS_13 §3.1, `_settings_client().analysis_defaults`) |
| Portal clients forward to internal services | ✅ | `fany_portal/clients.py:20-115` (`UpstreamClient` httpx protocol; `IngestionClient`: upload, list/get documents, checklist set/patch, coverage, request_list) |
| Graph storage, IFRS normalization, cross-document linking live in `services/graph` | ✅ | `fany_graph/` modules: `ifrs/`, `linker/`, `extraction/`, `registry.py` |
| Ingestion: SHA-256 dedupe per deal, encrypted uploads, checklist | ✅ | `fany_ingestion/registry.py:171-191` (`crypto.sha256_hex`, `crypto.seal`, key_id); `models.py:36-48` (`DOCUMENT_KINDS`, `CHECKLIST_STATUSES = missing/requested/received/not_applicable`) |
| Checklist `received` = file arrived only | ✅ | `models.py:48,96,111-134` — and `documents.status` (String(32), default `"received"`, with `extracted_at`, `classification_confidence`) already exists as a lifecycle home |
| Graph entities with provenance | ✅ | `fany_graph/extraction/models.py:28` (`Provenance`: `source_document_ulid`, `page`, `bbox`), `:46,86,103,121,138` — actual names are `ExtractedLineItem`, `ExtractedFootnote`, `ExtractedDisclosure`, `ExtractedManagementStatement`, `ExtractedExternalSignal` |
| Models service loads `AdjustedFinancials` and runs DCF/LBO | ✅ | `fany_models/runners.py` (`AdjustedFinancialsLoader`, `ModelsRunner`), `api/app.py:156`; `lbo.py`, `assumptions.py` exist |
| Output: `OutputContext`, citation discipline, request-list/screening/meeting-pack/report generators | ✅ | `fany_output/contracts.py:300-316` (docstring: every displayed number carries a `Citation` resolvable via `/audit/trace`; `template_version` field); `generators.py:249-508` (`meeting_pack_pdf`, `delta_memo_pdf`, `screening_pdf`, `disclosure_annex_pdf`, `vendor_security_pack_pdf`, `document_request_list_pdf`) |
| Audit service with store/trace/actor conventions | ✅ (structural) | `services/audit/src/fany_audit/{store,trace,api,flags,export,bus,anonymise}` |
| `AdjustedFinancials` is canonical; adjustments/flags carry ULIDs, provenance, confidence, recurrence | ✅ | `fany_config/adjusted_financials.py:47-130` — `AdjustmentLine` (`ulid`, `deal_id`, `line_item_ulid`, `delta_amount`, `rationale`, `confidence`, `ifrs_ref`, `rule_id`, `rule_version`, `agent_name`, `source_refs: list[str]`, `impact_estimate`, `one_off`); `FlagLine` (`ulid`, `target_ulid`, `category`, `materiality`, `confidence`, `recommended_verification`, + same provenance fields) |
| `fany_config.ids` ULID helpers; `__init__` export pattern fits a new `diligence.py` | ✅ | `ids.py:21` (`new_id`), `__init__.py:21-98` (module imports + `__all__`) |
| Connector models live in `deferred/integrations` | ⚠️ corrected | Repo-root package `deferred/integrations/src/fany_integrations` (`api`, `models`, `providers`, `routes`, `services`, `storage`) with own `infra/init/integrations_schema.sql`; there is **no** `services/integrations` service |

### Skills, tests, and operations

| Claim | Verdict | Evidence |
|---|---|---|
| Five skills with unique stable names | ✅ | `research/skills/*/SKILL.md` — `financial-due-diligence` (299 ln), `data-room-ingestion` (135), `commercial-due-diligence` (111), `lbo-modeling` (137), `spa-financial-mechanics` (137) |
| Duplicate `financial-due-diligence` skill file | ⚠️ stale | `research/initial/duediligence/SKILL.md` was **already deleted in commit `a9116ff`** — the same commit that added the plan. Milestone 0 item 1 was executed before the plan was committed |
| Named test files all exist | ✅ | `tests/agents/test_api.py`, `test_postgres_run_store.py` (3× `skipif`, infra-gated), `test_resumability.py`, `test_living_deal.py`, `test_bridge_invariant.py`, `test_contract.py`, `test_provenance.py`; `tests/{portal,audit,ingestion,models,output,fany_config}/` all exist |
| Migration pattern exists | ✅ | Alembic at `infra/migrations/versions/001-007*.py` + per-service init SQL in `infra/init/*_schema.sql` |
| Feature-flag/config convention | ✅ | `fany_config/settings.py:27` — `Settings(BaseSettings)`, env-driven, fail-fast at boot |
| `make demo-real` + Wirecard regression doc | ✅ | `Makefile:88-89` (`scripts/demo_real_wirecard.py`); `docs/demo/wirecard_real_result.md` (4/4 headline figures match published pages) |
| Test runner conventions | ✅ | `pyproject.toml:206-212` (`testpaths=["tests"]`; `integration`/`load` markers gated by `REQUIRES_INFRA`/`REQUIRES_LOAD_TEST`); Makefile `test`, `test-integration`, `lint`, `typecheck`, `portal-test` |
| `tests/conftest.py` runs hermetically | ✅ | Dummy LLM env vars set before `Settings` instantiation |

## Corrections applied to DD_SKILL_PLAN.md

1. **§2 (Integrations path):** connector models are in repo-root `deferred/integrations/src/fany_integrations`, not "under a service".
2. **§2.3 (entity names):** graph entities are `ExtractedLineItem` etc., each with a `Provenance` record — not `LineItem`.
3. **§2 (RunState bullet):** documented the exact 11 fields `to_dict()` persists and called out that `graph_slice`/`rule_adjustments`/`rule_flags`/`plan`/`results` do not survive restart.
4. **Milestone 0.1:** the duplicate SKILL.md was already removed in `a9116ff`; task converted to a verification + loader-guard step.
5. **§4.1 + Milestone 3.1/3.2 (ID mismatch):** the request contract used short IDs (`data_room`, `financial_dd`, …) while Milestone 3 registered different catalog IDs (`data_room_ingestion`, …). Unified on the §4.1 short IDs as canonical, with each catalog entry recording its skill source slug (`data-room-ingestion`, `financial-due-diligence`, `commercial-due-diligence`, `lbo-modeling`, `spa-financial-mechanics`).
6. **§4.1 + Milestone 4.4 (materiality inputs):** the context schema had no home for the deal multiple/EV that deterministic impact math requires. Added nullable `deal_multiple` and `enterprise_value` to the context contract.
7. **Milestone 2.3:** sharpened to the actual `to_dict()` field list.
8. **Milestone 4.1/4.2:** documented actual `AdjustmentLine`/`FlagLine` fields; `AdjustmentLine` has **no category field** today (only `one_off` + `rule_id`/`rule_version`), so category mapping defaults to `unclassified` unless rule metadata supplies one.
9. **Milestone 6.2:** lifecycle states should extend the existing `documents.status` column (already defaults to `received`), keeping `documents_checklist.status` untouched.
10. **Milestone 12.1:** named the convention — `fany_config.settings.Settings` (pydantic-settings, env-driven).

## Annotations added to DD_SKILL_PLAN_CHECKLIST.md

1. §2: baseline note that the duplicate skill source was removed in `a9116ff` (check retained as regression guard).
2. §7: clarify that lifecycle states extend `documents.status`, not `documents_checklist.status`.

## Residual risks for the implementer

1. **`source_refs` are plain strings today** (`list[str]` on both line types). The structured `DiligenceSourceRef` model needs a documented mapping from those strings via audit-trace resolution — do not silently reinterpret them.
2. **`DiligenceResult` inside `agent_runs.payload`:** JSONB column, no size constraint observed, but payload assumptions should be checked at Milestone 2 time (the plan already gates this with the persistence decision).
3. **Infra-gated acceptance:** the Postgres restart/rehydration criteria (`tests/agents/test_postgres_run_store.py`) only run with `REQUIRES_INFRA=1`; record them as unverified if infra is unavailable.
4. **Category mapping will start mostly `unclassified`** — expected and by design; enriching requires rule metadata, not rationale-text parsing.
5. **`documents.status` is a free string** — adding the lifecycle vocabulary should come with an Alembic migration and audit events per Milestone 6.
6. **graphify-out/graph.json is dated 2026-11-30** — run `graphify update .` after code changes per repo rules (already mandated by plan §6).
