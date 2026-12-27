# DD §14 release decision dossier

## Decision

- **Decision: `GO WITH FOLLOW-UP` — opt-in only.**
- Decider: **Lu (Yawo Kpotufe)**, recorded verbatim from his instruction
  of **2026-12-27**: « GO WITH FOLLOW-UP en opt-in, prépare le dossier
  §14 ».
- Scope of the GO: the diligence workstreams implemented in milestones
  0–12 may be enabled **explicitly, per deployment, by the operator**
  (procedure below). This decision does **not** change any production
  default, does not deploy or activate anything by itself, and does not
  authorise charging for optional workstreams (organisation enablement
  and pricing remain a separate decision, see
  [diligence_rollout.md](diligence_rollout.md)).
- Defaults after this decision, unchanged: only `data_room` and
  `financial_dd` enabled; external research off.

## Evidence summary

Milestones 0–12 merged to `master` as PRs #1–#13, plus the §13
evaluation (tranche A) as PR #14. Every PR merged only on green GitHub
Actions CI (python: ruff, mypy --strict, hermetic unit tests, Wirecard
e2e gate; portal: Vitest). Highlights of what shipped:

| Slice | PRs | Content |
|---|---|---|
| M0–M1 | #1 | Skill inventory, shared diligence contracts |
| M2–M3 | #2–#3 | Additive request/result plumbing (legacy unchanged), workstream catalog/planner/lifecycle |
| M4–M5 | #4–#5 | FDD finding register; deal-scoped review + audit (accepted requires rationale + source refs) |
| M6–M7 | #6–#7 | Data-room inventory/readiness; deterministic `.xlsx` reconciliation + reliability `recon-v1` |
| Wiring + M8 | #8–#9 | Ingestion → `execute_diligence` fail-closed; EN/FR report section, accepted-only conclusions, uncited amounts withheld |
| M9–M11 | #10–#12 | LBO review on the existing engine with input provenance; commercial DD (blocked honestly without evidence); SPA mechanics from accepted findings only |
| M12 | #13 | Feature flags with safe defaults, metrics (counts/rates only), operator guide |
| §13 eval | #14 | Synthetic evaluation suite, rubric, e2e acceptance (details in [diligence_evaluation.md](diligence_evaluation.md)) |

### §13 rubric (15 cases, scores earned by assertions)

| Workstream | Positive | Conflicting | Missing-evidence | Mean /12 |
|---|---:|---:|---:|---:|
| data_room | 12 | 12 | 10 | 11.33 |
| financial_dd | 12 | 12 | 10 | 11.33 |
| commercial_dd | 12 | 12 | 10 | 11.33 |
| lbo_review | 12 | 12 | 10 | 11.33 |
| spa_review | 11 | 11 | 10 | 10.67 |

No case scores 0 on factual accuracy, citation support, or
missing/conflicting handling; every workstream mean is ≥ 10/12.
End-to-end financial DD acceptance scenario: 10/10 checklist items
asserted hermetically (seeded tie-out debit 1750 vs credit 1500,
difference +250, reliability low; review + audit; cross-tenant 403;
idempotence). Determinism (double run identical modulo timestamps) and
replay diff (document change vs reviewer edit) verified.

### Honest limits of the evidence

- Evaluation fixtures are **synthetic and labelled** (`synthetic-v1`).
  They prove deterministic behaviour over known inputs, not real-world
  extraction accuracy.
- Wirecard: the hermetic regression path ran (19 passed, 1 skipped
  live variant); `make demo-real` (real 2017/2018 PDFs, network +
  Docling/OCR) was **not** re-run, and the documented real-filing
  baseline (4/4 headline figures, 1/4 PRD flags) is pinned by test,
  not re-verified.
- "Restart" in the e2e scenario is rehydration from the serialized
  `RunState` payload through the Postgres store's rehydration function;
  the Postgres row fetch itself is **not exercised** (infra-gated).
- Rubric scoring was two deterministic code passes, **not** independent
  human review; the §13 human double-scoring item stays unticked.
- `financial_dd` originally sat exactly at the 10.00 threshold
  (follow-up F2); F2 remediation landed 2026-12-27 and the re-run
  rubric mean is 11.33 (see register). The GO remains opt-in with
  follow-up, not default-on, until the other P0 gates close.

## Follow-up register

Priority key: **P0** = gate for default-on; **P1** = do before broad
opt-in rollout; **P2** = hygiene. Owners: `Lu` (operator/decision),
`Muse` (autonomous implementation in repo), `Human reviewer TBD`
(needs a named person — assignment is Lu's).

| ID | Item | Owner | Priority | Gate for default-on |
|---|---|---|---|---|
| F1 | Independent human double-scoring on the rubric overlap sample; resolve disagreements, update rubric wording if needed (checklist §13, unticked). Kit ready 2026-12-27: `docs/diligence_double_scoring_kit.md` + fillable `docs/diligence_double_scoring_sheet.md` (blind protocol, case-pack generation, adjudication rules); awaiting Lu assigning a reviewer | Human reviewer TBD (assign: Lu) | P0 | Yes |
| F2 | `financial_dd` remediation: (a) populate FDD support grades in the finding register; (b) reviewer-disputed finding caps conclusion status and emits an open item — **done 2026-12-27** (F2 remediation PR): grades derived from provenance (document-precise = B ceiling, system-only = C, uncited/assumption = D, explicit ref grade honoured), C/D and disputed findings cap conclusion at `partial`, disputed emits a deterministic open item; rubric re-run `financial_dd` 10.00 → **11.33** (12/12/10), other workstreams unchanged | Muse | P0 | Yes — **closed** |
| F3 | SPA issues carry an evidence grade field — **done 2026-12-27** (F3/F4 PR): `SpaIssue.support_grade` inherits the accepted finding's grade else derives from evidence refs (F2 provenance rule); legacy ungraded = `—`; rubric `spa_review` 10.67 → **11.33** | Muse | P1 | No — **closed** |
| F4 | Multi-entity entity field — **done 2026-12-27** (F3/F4 PR): additive nullable `NormalizedRecord.entity` from workbook `entity=` metadata or inventory `entity_name` stamp; combined tie-outs split per entity; no DB migration (records live in extraction JSON) | Muse | P1 | No — **closed** |
| F5 | Postgres rehydration verified against a real Postgres: diligence result survives `RunState.to_dict()` + Postgres rehydration (§4) and review state present after service restart (§6). Procedure: run the infra-gated tests with `REQUIRES_INFRA=1` against a disposable Postgres, or the equivalent manual run/restart/reload check on staging; record command + result in the checklist | Lu (provides infra) + Muse (runs/records) | P0 | Yes, unless explicitly waived by Lu in writing here |
| F6 | Alembic 008 migration verified on fresh **and** existing installs, rollback exercised (§12). Procedure: `alembic upgrade head` on a copy of an existing DB + fresh DB, then downgrade/upgrade round-trip; record in checklist. Until then, existing deployments apply 008 manually per rollout guide | Lu (deployment) + Muse (records) | P0 | Yes, unless explicitly waived by Lu in writing here |
| F7 | Add `services/diligence` to the mypy list in `.github/workflows/ci.yml` (agent GitHub App has no workflows permission), or grant that permission | Lu | P1 | No (Makefile typecheck already covers it) |
| F8 | §1 baseline items (legacy output without diligence; existing upload/routing/`AdjustedFinancials`/report/model tests) — verified via CI hermetic suite + `test_legacy_report_unchanged_without_diligence` and ticked in this dossier's PR; no further action | Muse | P2 | No |
| F9 | Organisation enablement + diligence pricing decision before charging for optional workstreams | Lu | P1 | Gate for charging, not for opt-in use |

No high-severity security, provenance, arithmetic, or tenant-isolation
issue is known open at decision time: deal-scoped authorization is
tested (cross-tenant 403), arithmetic is deterministic and tie-out
checked, uncited claims are withheld from reports, and the known
conclusion-calibration gap (F2b) was bounded by accepted-only report
conclusions and opt-in scope; F2 has since closed (see register).

## Opt-in activation procedure (operator, manual)

Nothing in this dossier activates anything. To opt a deployment in:

1. In the deployment's environment settings (for the compose prod
   stack: `infra/.env`, which is passed via `env_file` to all
   services; otherwise the agents service's env settings), set
   exactly:

   ```text
   FANY_DILIGENCE_ENABLED_WORKSTREAMS=data_room,financial_dd,commercial_dd,lbo_review,spa_review
   ```

   (Subset values are fine, e.g. add only `lbo_review`. Unknown IDs
   are dropped fail-closed; empty/invalid falls back to the base pair.
   Keep `FANY_DILIGENCE_EXTERNAL_RESEARCH_ENABLED=false` — external
   research is not part of this GO.)
2. If the deployment predates M6, first apply Alembic 008 manually
   (`alembic upgrade head` in the ingestion service environment; see
   rollout guide, Migrations).
3. Restart the agents service (settings are validated at boot).
4. Verify after activation:
   - Run a diligence request selecting each newly enabled workstream on
     a test deal: stages report `complete`/`partial`/`blocked` with
     reasons — never `skipped / feature_flag_disabled`.
   - Run one legacy `screening`/`full` run without diligence: response
     contract unchanged.
   - Check the report section renders with reliability/conclusion
     disclosure, and that a missing-evidence case reports
     blocked/not-assessed rather than inventing content.
5. Watch, for the first opt-in period: `summarize_diligence_metrics`
   aggregates (stage durations, blocked/partial/skipped rates,
   evidence coverage, review overrides — counts/rates only), plus
   agents service error logs. A rising blocked rate usually means
   missing evidence in data rooms, not a defect; a rising partial rate
   with low reliability means reconciliation exceptions need review.

**Rollback:** set the variable back to `data_room,financial_dd` (or
unset it) and restart the agents service. No data migration is needed
to disable; persisted diligence results remain readable and legacy runs
are unaffected.

## Criteria for default-on (future decision)

Changing the shipped default beyond `data_room,financial_dd` requires
a new recorded decision by Lu, and all of:

1. F1 human double-scoring done, disagreements resolved, rubric means
   still ≥ 10/12 per workstream with no critical zero.
2. ~~F2 `financial_dd` remediation merged and re-evaluated~~ — done
   2026-12-27 (mean 11.33, disputed-finding behaviour asserted).
3. F5/F6 infra verification executed and recorded in the checklist, or
   explicitly waived by Lu in this dossier with rationale.
4. F7 CI mypy coverage in place.
5. Opt-in period metrics reviewed (blocked/partial rates, overrides)
   with no unresolved high-severity finding.

## Release notes (supported formats and limitations)

- Financial statements: PDF extraction with page provenance;
  adjusted-financials bridge is the EBITDA source of truth.
- Workbooks: `.xlsx` only, one declared shape (trial balance and/or
  monthly P&L/BS, declared currency + scale). `.xls`/`.xlsm`/other
  layouts produce review exceptions, never guesses. No currency/scale
  defaults, no sign flips, no rescaling.
- Commercial/SPA: typed user-supplied evidence records only. No
  external research provider is configured; no customer evidence is
  generated. SPA output is negotiation support for counsel, not legal
  advice.
- All five workstreams are deterministic code; no prompt templates are
  packaged (`prompt_template_version = "none-deterministic-1.0"`).
- Reports present only accepted findings as conclusions; proposed
  findings keep status labels; uncited numeric amounts are withheld as
  `not assessed (no source citation)`.
- Billing derives from the existing `screening`/`full` mode only;
  selecting diligence workstreams does not change price.
