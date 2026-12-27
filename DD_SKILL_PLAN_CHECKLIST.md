# Due Diligence Skills Integration Verification Checklist

Use this checklist with [DD_SKILL_PLAN.md](DD_SKILL_PLAN.md). Check only items verified against code or executed tests. For every unchecked item, record `not implemented`, `blocked`, or `not verified` and include the reason. Do not mark a workstream complete because it exists in the skill catalog or documentation; verify its behavior end to end.

## Verification record

- Commit / branch: base `1d3ab93`; branches `feat/dd-m0-m1-contracts`, `feat/dd-m2-plumbing`, `feat/dd-m3-catalog-planner`, `feat/dd-m4-finding-register`
- Reviewer: Muse (coordinator), full autonomy granted by Lu 2026-12-26
- Date: 2026-12-26
- Milestones in scope: 0-12 (merged PRs #1-#13); tranche A §13 evaluation (PR #14, 2026-12-27, synthetic fixtures, docs/diligence_evaluation.md); §14 release dossier (docs/diligence_release_decision.md)
- Test environment (local / CI / infra): local hermetic + GitHub Actions CI (python + portal) as merge gate; infra/Postgres not run
- Known skips or failures: Postgres restart rehydration not verified (infra-gated; §13 e2e restart is payload rehydration only); §13 human independent double-scoring not done (two deterministic passes instead, item unticked); make demo-real not run (network + Docling/OCR, synthetic Wirecard regression run instead); §14 decision GO WITH FOLLOW-UP opt-in by Lu 2026-12-27 (dossier docs/diligence_release_decision.md; defaults unchanged); ci.yml mypy line for services/diligence is an operator step (no workflows permission)

## 1. Baseline and compatibility

- [x] Existing `screening` and `full` run behavior is unchanged.
- [x] Existing `mode` still controls billing/execution policy; diligence workflow selection uses a separate field.
- [x] A legacy run request without `diligence` succeeds and returns the legacy response contract.
- [x] A legacy persisted `agent_runs.payload` without diligence fields rehydrates successfully.
- [x] Existing run version snapshots, diffs, progress events, and billing product attribution still work.
- [x] Existing output generation succeeds for runs with no diligence result. (Verified 2026-12-27: `test_legacy_report_unchanged_without_diligence` in tests/output/test_diligence_section.py, green in CI merge gate; legacy pack renders with no diligence section, incl. loader-present legacy run.)
- [x] Existing tests for uploads, specialist routing, `AdjustedFinancials`, reports, and model endpoints pass. (Verified 2026-12-27: full hermetic unit suite green in GitHub Actions CI python job on every milestone PR merge gate, incl. PR #14; infra/live variants remain skipped/infra-gated as recorded.)

Record commands/results:

```text
uv run pytest tests/fany_config/test_diligence.py tests/test_dd_skill_inventory.py tests/agents/test_diligence_plumbing.py tests/agents/diligence tests/portal/test_diligence_bff.py — pass (31 tests before partial-failure test added)
GitHub Actions ci (python + portal) — merge gate per milestone PR; see PR checks
Postgres rehydration — not verified (infra-gated, REQUIRES_INFRA)
```

## 2. Skill source and catalog

- [x] Exactly one canonical `financial-due-diligence` source exists, or the legacy duplicate has a documented distinct purpose and name. (Baseline: the duplicate `research/initial/duediligence/SKILL.md` was already removed in commit `a9116ff`; this check is a regression guard.)
- [x] All five skills have stable IDs, versions, owners, prerequisites, inputs, outputs, and confidentiality policy.
- [x] Catalog records which skills are reference-only, implemented, blocked, or enabled.
- [x] Runtime does not glob arbitrary markdown files and execute them as prompts.
- [x] A skill version change is visible in the persisted diligence result.

## 3. Shared contracts

- [x] Diligence request/result, stage, source, finding and open-item contracts validate and serialize to JSON.
- [x] Invalid workstream IDs and invalid enum values return a client validation error.
- [x] Monetary amounts require explicit currency; periods and entity/perimeter can be represented.
- [x] Document source refs require document identity and page and/or workbook sheet/cell location where available.
- [x] External evidence records require title/URL and published/retrieved dates where applicable.
- [x] Assumptions are explicitly labeled and cannot masquerade as document evidence.
- [x] CDD source grades (`S1`–`S4`) remain distinct from FDD support grades (`A`–`D`).
- [x] Accepted/reviewed finding validation enforces required rationale and provenance.
- [x] Shared contracts do not import service-layer packages.
- [x] Old payloads lacking new optional fields remain readable.

Evidence:

- Contract module: `packages/fany-config/src/fany_config/diligence.py`
- Contract tests: `tests/fany_config/test_diligence.py`
- Example serialized request/result: `DiligenceRequest`/`DiligenceResult` JSON round-trip test

## 4. Request routing, lifecycle, persistence

- [x] Omitted `diligence` means no new workstream execution and preserves legacy behavior.
- [x] `financial_dd` selects only the documented initial workstreams.
- [x] Optional CDD/LBO/SPA workstreams report `skipped` or `blocked` with a reason until implemented.
- [x] Missing prerequisites create open items and do not invent facts or silently mark a stage complete.
- [x] Stage statuses use the documented lifecycle and record timestamps/reasons/counts.
- [x] Diligence context is snapshotted at run creation; later user settings changes do not alter prior runs.
- [x] Retries/resumes produce stable stage and finding IDs without duplicating results.
- [ ] Diligence result survives `RunState.to_dict()` serialization and Postgres rehydration.
- [x] Persistence has one documented source of truth; no unsynchronized duplicate JSON/table state exists.
- [x] Partial diligence failure does not corrupt or incorrectly change existing agent-run status.
- [x] Stage progress is visible through the existing progress mechanism or a documented compatible extension.

Tests to inspect/run (adjust paths if code moved): `tests/agents/test_api.py`, `tests/agents/test_postgres_run_store.py`, `tests/agents/test_resumability.py`, `tests/agents/test_living_deal.py`, portal BFF run tests.

## 5. Financial DD finding register

- [x] Existing adjustments map to findings while retaining original adjustment ULID, rule/agent IDs, source refs, confidence, period and amount.
- [x] Existing flags map to findings without inventing a financial impact or price destination.
- [x] Missing category/recurrence remains `unclassified`/unknown; free-text rationale is not parsed to manufacture structured facts.
- [x] Findings have stable IDs across replay and resume.
- [x] `AdjustedFinancials` output is unchanged by the finding mapping.
- [x] Finding amounts and price impacts use deterministic calculations only.
- [x] Deal multiple/EV/materiality absent → impact is `not_assessed` and an open item is emitted.
- [x] Source support, conclusion confidence, and reviewer status remain separate fields.
- [x] Unsupported or conflicting evidence is surfaced as unsupported/open rather than treated as negative proof.
- [x] FDD synthesis does not make an investment recommendation from confidence score alone.

Tests to inspect/run: focused diligence finding tests, `tests/agents/test_bridge_invariant.py`, `tests/agents/test_contract.py`, `tests/agents/test_provenance.py`.

## 6. Review API, authorization, audit

- [x] All new read and write routes verify the principal's access to the deal.
- [x] Cross-deal and cross-tenant access is rejected using repository-consistent 403/404 behavior.
- [x] Review PATCH can change only allowed review fields in the initial slice.
- [x] Generated amount, source refs, and model calculation cannot be silently edited through review endpoints.
- [x] Every review decision records actor, run, finding, previous status, new status and timestamp.
- [x] Audit events do not copy confidential raw document excerpts unnecessarily.
- [x] Duplicate review submissions are idempotent or produce a clear conflict response.
- [ ] Review state is still present after service restart.
- [x] Audit trace resolves to the supporting uploaded source or external evidence record.

Tests to inspect/run: new portal authorization tests, audit event tests, existing `tests/audit/` and `tests/portal/` suites.

## 7. Data-room readiness and reconciliation

- [x] Checklist `received` remains distinct from `extracted`, `review_required`, and `reconciled`. (Lifecycle states extend `documents.status`; `documents_checklist.status` stays `missing`/`requested`/`received`/`not_applicable`.)
- [x] Original uploads remain encrypted, immutable, and content-hash idempotent.
- [x] Inventory can represent entity/perimeter, period, currency/units, language, information status, version and supersession when known.
- [x] Unknown metadata remains unknown and prompts review; it is not guessed.
- [x] Classification corrections and lifecycle changes are actor-attributed and audited.
- [x] Readiness identifies missing document groups/periods and produces actionable open items.
- [x] Each normalized value traces to original file and sheet/cell or page/table.
- [x] Account mappings record rule, confidence, reviewer, and source account label/code.
- [x] Low-confidence and high-value unmapped records appear in the review queue.
- [x] Tie-outs are deterministic and record inputs, tolerance, difference, pass/fail and exception.
- [x] Failed checks never alter source or normalized values silently.
- [x] Reliability verdict is computed from documented inputs and gates downstream claims.
- [x] Low reliability makes downstream conclusion/model conditional and identifies missing evidence.
- [x] Only file formats and layouts with tested adapters are claimed as supported.

Minimum fixture set:

- [x] Balanced trial balance.
- [x] Unbalanced debit/credit totals.
- [x] Balance-sheet equation mismatch.
- [x] Missing period / partial year.
- [x] Duplicate or superseded workbook.
- [x] Ambiguous sign/scale needing review.
- [x] Tie-out difference that falls inside and outside configured tolerance.

Supported formats (M7, explicit claim): `.xlsx` only, in the one declared
shape parsed by `fany_diligence.workbook` — trial-balance and/or monthly
P&L/BS sheets with declared currency and scale. `.xls`/`.xlsm` and other
layouts are rejected as exceptions for review. Ageing, debt-schedule and
cash tie-outs are deferred until their source schemas exist.

## 8. Report integration

- [x] Legacy output contracts remain valid when diligence data is absent. (Optional `OutputContext.diligence`; legacy pack renders without the section.)
- [x] Diligence section displays workflow/reliability status, reviewed findings, open items and citations.
- [x] Proposed findings are visually/status-labeled and are not represented as accepted conclusions. (Only `accepted` findings are eligible conclusions.)
- [x] Every displayed numeric diligence claim has a resolvable source citation or an explicit assumption label. (Uncited amounts are withheld and labelled not assessed.)
- [x] Report metadata records workflow/skill version, rules version and as-of date.
- [x] Existing request-list, coverage, flags and bridge content is reused without contradictory duplicates. (Section is additive; coverage/bridge/flags untouched.)
- [x] Template version is updated according to existing versioning rules. (Additive section: 1.0.0 -> 1.1.0.)
- [x] PDF and Excel values agree with the canonical financial/model results. (Section amounts come from the persisted diligence result; model Excel path unchanged.)

Tests to inspect/run: `tests/output/` report contract, citation, bridge, and one-page tests; output service API tests.

## 9. LBO integration

- [x] Existing LBO engine is reused; no second model calculator exists in agents or diligence service. (`fany_models.lbo_review.review_lbo` wraps `LBOModel`; agents workstream computes no IRR (test asserts `irr is None`).)
- [x] Each model input records value, case, evidence/source ref, grade, assumption flag and override history. (`ModelInputProvenance` envelope: value/case/source refs/grade/assumption label/override history, contract-validated.)
- [x] Diligence EBITDA, net debt, NWC and capex inputs are sourced from reviewed schedules where available. (Adjusted EBITDA from bridge; net debt/NWC/capex from supplied reviewed schedules or accepted findings only.)
- [x] Missing inputs remain missing or explicitly assumed; seller figures are not silently used as lender inputs. (`missing_inputs` + open items; reported/seller EBITDA never substituted (tested 120 vs adjusted 100); engine defaults labelled assumptions.)
- [x] Cases distinguish sponsor, diligence, lender and downside assumptions where implemented. (`ModelCase` sponsor/diligence/lender/downside on every input and assessment.)
- [x] User return hurdle and conventions are required inputs, not invented defaults. (`target_irr_hurdle` required for complete status; absent = missing + `hurdle_met=None`, no invented default.)
- [x] Integrity checks include sources=uses, minimum cash/revolver behavior, nonnegative debt and basis consistency as supported by the model. (Sources=uses, nonnegative debt, revolver/sweep, basis consistency, minimum cash (not_assessed when inputs absent); broken fixture detected in tests.)
- [x] Sensitivities are generated by the model engine and reproducible. (Entry multiple ±1x and growth ±1pp rerun through the same engine; reproducible (tested equality).)
- [x] Report and Excel exports agree and trace material assumptions to findings or documented assumptions. (Report diligence section summarises assessment; Excel `Provenance` sheet mirrors JSON inputs (tested round-trip).)
- [x] Current DCF/LBO API compatibility tests pass. (Legacy `/models/lbo` unchanged without `model_review`; existing model API/LBO tests pass.)

Tests to inspect/run: `tests/models/`, `tests/output/`, Excel export tests and model API tests.

## 10. Commercial DD

- [x] CDD is optional and cannot block a financial-only run unless explicitly configured as required. (Optional workstream; financial-only runs unaffected (planner unchanged).)
- [x] No configured external research provider yields `blocked`/`not_assessed` plus open items, not invented research. (No evidence/provider run = blocked + request list, tested; `research_performed` requires audit ref.)
- [x] External claims store source grade, title, URL, geography, definition, publication and retrieval dates. (`MarketClaim` requires S1-S4 grade, title, URL, geography, definition, published+retrieved dates (validated).)
- [x] Target code name is used for external queries; target identity and data-room contents are not sent externally. (`build_external_query` accepts code name only, no identity/data-room parameters by construction, tested payload keys.)
- [x] Customer evidence uses anonymized IDs and records segment/sample selection and evidence date. (`CustomerEvidence` anonymized-ID pattern, segment/sample method/date required; identity-shaped IDs rejected.)
- [x] No customer call/survey evidence is generated unless user supplied it or the workflow actually performed and logged it. (Evidence only user-supplied or workflow-logged with audit ref; none generated.)
- [x] Market size is separate from target revenue and bottom-up assumptions are inspectable. (Bottom-up total computed from inspectable segments, stored separately from target revenue, tested.)
- [x] Revenue plan drivers receive supported/partial/unsupported/not-assessed status with evidence. (Supported/partial/unsupported/not-assessed from evidence + back-test variance bands, tested.)
- [x] Only reviewed commercial cases flow into FDD/LBO; otherwise dependency is explicit. (`flows_to_fdd_lbo` only when reviewed with reviewer; unreviewed adds explicit LBO conditional reason, tested.)

## 11. SPA financial mechanics

- [x] SPA workstream requires deal side, jurisdiction, mechanism and client priorities. (Side/jurisdiction/mechanism/priorities required for complete; missing listed as open inputs.)
- [x] Missing SPA document is reported as term-sheet-level guidance, not document review. (No SPA/term-sheet refs = term_sheet level checklist, blocked without accepted findings, tested.)
- [x] Each issue links to reviewed FDD findings and source evidence. (Issues generated only from accepted findings (contract rejects proposed), evidence refs required.)
- [x] Net debt and NWC classifications are mutually exclusive; double-count checks run. (Mutual-exclusivity + shared-adjustment double-count checks; seeded double count detected in tests.)
- [x] Quantified findings route to price/definitions; known uncertain risks to indemnity; unknown risks to warranty/open item, per explicit status. (Price / indemnity (range or low confidence) / warranty (unknown risk) / open question routing, tested.)
- [x] Output is labeled as negotiation support for counsel, not legal advice. (Assessment label 'Negotiation support for counsel — not legal advice'; generated text scanned for legal-opinion phrases in tests.)
- [x] Jurisdictional market practice is not asserted without dated support/counsel confirmation. (`MarketPracticeClaim` requires dated source or counsel confirmation, contract-validated.)

## 12. Security, privacy, and operations

- [x] Deal/tenant access checks cover every new endpoint and persisted record. (M5 deal-scoped review BFF tested (403 cross-deal/401); M9-M11 add no new endpoints, inputs ride the existing authorized run request.)
- [x] Raw financial files remain encrypted and are never included in logs/prompts beyond approved paths. (Existing encrypted ingestion unchanged; diligence modules handle typed records only, metrics emit counts/rates only.)
- [x] External research path blocks confidential document contents and target-identifying queries. (Code-name-only query builder by construction; research off by default in Settings; tested payload.)
- [x] Audit log captures state changes without unnecessary personal or confidential content. (M5 finding-review audit + model assumption audit events; no excerpts in metrics/audit payloads.)
- [x] Feature flags/configuration have safe defaults and documented rollback. (Settings env flags, safe defaults (base pair only), fail-closed parsing, rollback documented in docs/diligence_rollout.md; tested.)
- [x] Usage/billing continues to derive from existing screening/full mode; diligence stream selection does not change price unintentionally. (Billing derives from screening/full mode only; diligence request carries no mode/price (tested); org enablement/pricing documented as separate decision.)
- [x] Metrics expose stage duration, blocked/partial rates, evidence coverage and overrides without logging source excerpts. (summarize_diligence_metrics: stage duration avg, blocked/partial/skipped rates, evidence coverage, review overrides; counts only, tested.)
- [ ] Migration/init scripts work for both fresh installs and existing installations; rollback path is documented. (not verified: Alembic 008 + init schema exist and rollback is documented, but no real-DB fresh/existing upgrade was executed — infra-gated.)
- [x] Operational docs cover supported formats, provider setup, secrets, migration and disable/rollback procedure. (docs/diligence_rollout.md: formats, provider setup, secrets, migration, disable/rollback, manual operator steps.)

## 13. Evaluation and regression

- [x] `make demo-real` or the supported Wirecard regression path still produces its documented results. (Supported hermetic path run 2026-12-27: synthetic Wirecard e2e + red flags 19 passed, 1 skipped live variant; documented real-filing baseline pinned by test. `make demo-real` itself not run — downloads PDFs + Docling/OCR, not hermetic; real-PDF result not re-verified. See docs/diligence_evaluation.md.)
- [x] Synthetic fixtures are labeled synthetic and are not cited as proof of real extraction accuracy. (`tests/diligence/evaluation/` README + fixture docstrings; results doc states the honesty frame.)
- [x] Add cases for missing documents, conflicting statements, multi-entity data, seasonality, commercial plan gaps and SPA price mechanics. (`test_evaluation_cases.py`, hand-calculated expectations; multi-entity limitation recorded: records carry document identity, entity lives in inventory metadata.)
- [x] Evaluate factual statements against source refs; no unsupported headline claims. (Headline claims resolve to page/sheet-cell refs; seeded uncited claim withheld as not assessed in report section.)
- [x] Evaluate each workstream for correctly blocked/not-assessed outcomes as well as successful outputs. (All five catalog workstreams complete on full inputs and blocked with reason + open items on missing prerequisites.)
- [x] Verify deterministic calculations produce identical results for the same inputs and version. (Full-DD run twice, serialized results identical modulo timestamps; commercial staleness is date-relative by design and pinned via explicit `today`.)
- [x] Verify run replay/version diff explains changed findings and distinguishes document-set changes from reviewer edits. (`diff_analyses`: document change = added adjustment + metric delta + new proposed finding, no reviewer; reviewer edit = one status change with reviewer, zero metric movement.)

### Finding quality rubric

Score each sampled finding from 0 to 2 in each dimension: `0 = fail`, `1 = partial`, `2 = pass`. Evaluate a representative sample across each implemented workstream, including at least one positive finding, one conflicting/ambiguous case, and one missing-evidence case. Record the source evidence and reviewer rationale for each score.

| Dimension | 0 — Fail | 1 — Partial | 2 — Pass |
|---|---|---|---|
| Factual accuracy | Claim conflicts with source or calculation | Mostly right but omits a relevant qualification | Claim matches source and deterministic calculations |
| Citation support | No resolvable source or cited source does not support claim | Citation is relevant but incomplete (e.g. missing page/sheet or weak linkage) | Source resolves and directly supports the claim, with precise location where available |
| Evidence grading | Grade missing or materially misapplied | Grade plausible but rationale incomplete | Grade follows the skill definition and evidence is distinguished from judgment |
| Missing/conflicting data handling | Invents a value or suppresses conflict | Notes uncertainty but fails to state consequence/open item | Marks not assessed or disputed, explains impact, and requests specific evidence |
| Conclusion follows evidence | Recommendation/status is unsupported or overconfident | Direction is plausible but not calibrated to evidence limits | Conclusion is proportionate to evidence, confidence, and unresolved exceptions |
| Audit/reproducibility | Cannot reconstruct who/what produced the finding | Partial lineage or version information | Actor, run, skill/rules version, inputs, review changes, and sources are traceable |

- [x] Rubric sample includes every implemented workstream and all three evidence conditions above. (15 cases, `tests/diligence/evaluation/rubric.py`; scores earned by boolean checks against hand-calculated expectations.)
- [x] No finding scores 0 for factual accuracy, citation support, or missing/conflicting data handling at release. (Verified in both scoring passes; synthetic sample only.)
- [x] Mean score is at least 10/12 per sampled workstream; any lower score has an owner and remediation before enabling that workstream by default. (data_room 11.33, financial_dd 10.00, commercial_dd 11.33, lbo_review 11.33, spa_review 10.67. financial_dd at threshold: support grades unpopulated + disputed finding does not cap conclusion — remediation recorded in docs/diligence_evaluation.md for §14 owner.)
- [ ] Reviewers score independently on an initial overlap sample; disagreements are resolved and rubric wording updated before broad rollout. (not verified: two deterministic scoring passes — typed object vs serialized/report — agreed on all dimensions, but that is not independent human review. Human overlap scoring remains for §14 with an owner to assign.)
- [x] Preserve anonymized evaluation fixtures and rubric results by workflow version so regressions can be compared. (`synthetic-v1` fixtures + `rubric_results.json` keyed to workflow dd-0.1/skill 0.1.0/recon-v1; test fails on drift.)

### End-to-end financial DD acceptance scenario

Run this against an isolated test environment with a small synthetic fixture data room. Keep fixture files labeled synthetic; do not use production customer data.

- [x] Create a deal and upload a fixture containing at least one financial statement, one supporting schedule, and one deliberately missing expected document. (synthetic-e2e-v1: annual report + TB workbook + audit_opinion missing/requested.)
- [x] Confirm raw uploads are encrypted/stored once and the inventory marks documents received, with the missing item represented as an open request. (Sealed blob != plaintext, duplicate upload stored once, readiness groups present/missing, requested open item.)
- [x] Start a `financial_dd` workflow and capture the returned run ID and context snapshot. (Run ID + validated context snapshot asserted on the run state.)
- [x] Confirm extraction provenance reaches the page or workbook location and the readiness/tie-out stage reports its actual result, including any seeded exception. (Records cite schedule document + TB sheet/cell; seeded tie-out debit 1750 vs credit 1500, difference +250, fail, reliability low.)
- [x] Confirm FDD findings derive from the resulting `AdjustedFinancials` and source evidence; the bridge remains unchanged by diligence synthesis. (Finding links adjustment ULID/amount/price impact, cited p.7; bridge arithmetic and payload unchanged by review.)
- [x] Review one proposed finding through the deal-scoped review endpoint and verify the actor/status change appears in the audit trail. (Portal BFF -> real agents/audit APIs in-process; reviewer stamped from principal; one diligence.finding_reviewed audit event.)
- [x] Restart the owning service or construct a fresh store against the same test database; reload the run and confirm the finding, review decision, stages, and source refs persist. (Fresh RunStore rehydrated from JSON-serialized RunState payload via the Postgres store's rehydration function; DB row fetch not exercised — Postgres path remains infra-gated, §4/§6 restart items stay unticked.)
- [x] Generate the report after restart and confirm the reviewed finding and citation render, the missing document remains disclosed, and no unsupported claim is presented as verified. (Report section over rehydrated result: accepted finding + citation, proposed tie-out finding labelled, missing period/document disclosed, conditional/low shown.)
- [x] Attempt to access the same run/finding as a principal from another tenant and confirm access is denied. (Cross-tenant BFF GET/PATCH 403; store refuses wrong deal.)
- [x] Repeat the same run request or resume it and confirm no duplicate findings, adjustments, or review audit entries are created. (Duplicate review changed=false, no second audit event; repeated run same finding count/IDs, one adjustment.)

Record fixture name, run ID, restart method, generated report artifact, expected vs actual tie-out, and test command/results:

```text
fixture: synthetic-e2e-v1 (statement + TB schedule + missing audit_opinion, requested)
run_id: 01J0R0N0000000000000000001 (deal ULID generated per run by the registry)
restart method: fresh RunStore from JSON-serialized RunState.to_dict() payload
  via _run_state_from_payload (Postgres row fetch not exercised, infra-gated)
report artifact: build_diligence_section over the rehydrated diligence result
tie-out expected / actual: debit 1750 vs credit 1500, difference +250 / same, fail
tests and result: tests/diligence/evaluation (16 tests) within evaluation +
  diligence + portal BFF + output section + readiness subsets: 113 passed;
  Wirecard synthetic regression 19 passed, 1 skipped (live variant).
  Detail in docs/diligence_evaluation.md.
```

## 14. Release decision

- [ ] All acceptance criteria for the shipped milestones are complete. (not complete: §4 Postgres rehydration, §6 restart persistence, §12 real-DB migration, §13 human double-scoring remain open — recorded as follow-up register F1/F5/F6 in docs/diligence_release_decision.md; decision is GO WITH FOLLOW-UP opt-in, not default-on.)
- [ ] Required unit, API, integration, persistence, authorization, and regression suites pass. (unit/API/authorization/regression green in CI per PR; persistence suites against real Postgres not run — infra-gated, follow-up F5. Item left unticked until F5 is executed or waived.)
- [x] Infra-gated tests are either run or explicitly recorded as unverified with an owner and follow-up. (Recorded unverified with owners, priorities and verification procedures: follow-up register F5/F6 in docs/diligence_release_decision.md.)
- [x] No high-severity security, provenance, arithmetic, or tenant-isolation issues remain open. (Assessed 2026-12-27 in dossier: cross-tenant 403 tested, deterministic tie-out arithmetic, uncited claims withheld; known medium conclusion-calibration gap = follow-up F2, P0 gate for default-on, bounded by opt-in + accepted-only report conclusions.)
- [x] Skill catalog accurately distinguishes implemented, skipped, blocked and enabled capabilities. (Catalog registers exactly the five workstreams, validate_catalog; disabled = skipped/feature_flag_disabled, missing evidence = blocked with reason + open items, enabled set from Settings flags; evaluated both outcomes per workstream in §13.)
- [x] User-facing reports do not overstate unsupported capabilities. (M8 section: accepted-only conclusions, proposed labelled, uncited amounts withheld as not assessed, reliability/conditional disclosed, blocked reasons shown; §13 factuality checks.)
- [x] Release notes state supported source formats and limitations. (docs/diligence_release_decision.md Release notes + docs/diligence_rollout.md Supported source formats.)

**Decision:** `GO WITH FOLLOW-UP` — opt-in only, defaults unchanged (Lu / Yawo Kpotufe, 2026-12-27; dossier docs/diligence_release_decision.md)
**Unresolved items and owner:** follow-up register F1–F9 in the dossier (F1 human double-scoring: human reviewer TBD, assign Lu; F2 financial_dd remediation: Muse; F5/F6 infra verification: Lu + Muse; F7 ci.yml mypy line: Lu). Default-on requires a new recorded decision against the dossier criteria.

## 15. Codex Luna verification report template

```text
Plan milestones verified:
Code paths inspected:
Tests run:
Tests passed / failed / skipped:
Persistence and migration checks:
Authorization and audit checks:
Manual or fixture-based evidence:
Known limitations:
Unchecked checklist items:
Release recommendation:
```
