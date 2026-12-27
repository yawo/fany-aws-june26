# DD §13 evaluation results (tranche A)

Date: 2026-12-27. Workflow `dd-0.1`, skill `0.1.0`, reconciliation
`recon-v1`, fixtures `synthetic-v1`
(`tests/diligence/evaluation/`, see its README).

**Honesty frame.** All evaluation fixtures are synthetic and anonymized.
They prove deterministic behaviour over known inputs — blocked/not-assessed
handling, arithmetic, citations, determinism, replay diff — and are not
evidence of real-world extraction accuracy. No production code was changed
for this tranche; the gaps below are recorded for the §14 release decision,
not silently fixed or hidden. Feature-flag defaults are unchanged
(`data_room,financial_dd` only).

## What was evaluated

- Cases: missing documents (readiness blocked, `requested` open item),
  conflicting statements (monthly vs stated annual, difference −600),
  multi-entity (inventory entity/perimeter + per-document reconciliation),
  seasonality (December peak ties; missing peak fails, difference −550),
  commercial plan gaps (unsupported driver at +60% variance, stale claim,
  unreviewed case excluded from LBO), SPA price mechanics
  (price/indemnity/warranty routing, seeded net-debt/NWC double count).
- Factuality: headline claims (bridge, price impact = delta × multiple,
  bottom-up total separate from target revenue, LBO schedule inputs, SPA
  issue amounts) resolve to source refs with page or sheet/cell; a seeded
  uncited numeric claim is withheld in the report section as
  `not assessed (no source citation)`.
- Every implemented workstream (`data_room`, `financial_dd`,
  `commercial_dd`, `lbo_review`, `spa_review`) evaluated for both
  complete and blocked outcomes; blocked always carries a reason and an
  open item requesting specific evidence.
- Determinism: full-DD run executed twice over identical inputs/version
  produces identical serialized results modulo timestamps. One explicit
  date-relative input exists by design: commercial claim staleness uses
  `today` (pinned to the evaluation date in the builder test).
- Replay/version diff (`diff_analyses`): a document-set change shows
  added adjustment, EBITDA metric delta and a new proposed finding with
  no reviewer; a reviewer-only edit shows exactly one finding status
  change with reviewer and zero adjustment/metric movement.

## Rubric sample (earned scores, two deterministic passes)

15 cases: every workstream × {positive, conflicting, missing-evidence},
0–2 on the six checklist dimensions, each dimension two boolean checks
computed from the actual result against hand-calculated expectations.
Scorer A reads the typed result object; scorer B re-parses the serialized
JSON and the rendered report section. Full per-dimension scores, source
evidence and rationale are in
`tests/diligence/evaluation/rubric_results.json`, preserved by workflow
version; the test suite fails if committed results drift from computed
scores. The two passes agreed on every dimension (no disagreements).

| Workstream | Positive | Conflicting | Missing-evidence | Mean /12 |
|---|---:|---:|---:|---:|
| data_room | 12 | 12 | 10 | 11.33 |
| financial_dd | 12 | 12 | 10 | 11.33 |
| commercial_dd | 12 | 12 | 10 | 11.33 |
| lbo_review | 12 | 12 | 10 | 11.33 |
| spa_review | 12 | 12 | 10 | 11.33 |

No case scores 0 on factual accuracy, citation support, or
missing/conflicting handling. Every workstream mean is ≥ 10/12.
(F2 update, 2026-12-27: `financial_dd` positive/conflicting rose
11→12 and 9→12 after the remediation below; same cases, same rubric.
Scorer B's grade check was scoped to each workstream's own payload
section, since FDD findings now carry grades in every result and an
unscoped search would credit them to LBO inputs.)
(F3/F4 update, 2026-12-27: `spa_review` positive/conflicting rose
11→12 after SPA issues gained the FDD support grade; same cases, same
rubric. All five workstream means are now 11.33.)
Missing-evidence cases cap at 10 by construction: correct refusal earns
the handling/conclusion/audit points, but there is no precise citation or
evidence grade to award full marks for.

**Double-scoring call.** The checklist item "reviewers score independently
on an initial overlap sample" is left **unticked**. Two deterministic
code passes by the same author are not independent human review; they
catch representation drift (object vs persisted JSON vs report) only.
Human overlap scoring remains a §14/release activity with a named owner
to assign. Kit prepared 2026-12-27: `docs/diligence_double_scoring_kit.md`
(blind protocol, verbatim rubric anchors, case-pack generation command,
adjudication thresholds) + fillable sheet
`docs/diligence_double_scoring_sheet.md`; F1 closes when the filled sheet
and adjudication note are recorded here.

### Remediation notes (owner: §14 release decision)

1. ~~`financial_dd` mean is exactly 10.00, the threshold~~ — **resolved
   by F2 (2026-12-27)**, mean now 11.33. The register populates FDD
   support grades from provenance only (precise document citation = B,
   the register ceiling — it cannot prove A-grade reconciliation;
   system-only refs = C; uncited/assumption-only = D; an explicit grade
   on a source ref is honoured), grade C/D findings cap the conclusion
   at `partial`, and a reviewer-disputed finding caps
   `supported`→`partial` and emits a deterministic open item (leaving
   disputed closes the item; only a rerun restores `supported`).
2. ~~SPA issues carry evidence refs but no evidence grade field~~ —
   **resolved by F3 (2026-12-27)**: `SpaIssue.support_grade` inherits the
   accepted finding's grade, else derives from its evidence refs with
   the same provenance-only rule as F2; legacy payloads validate
   ungraded (rendered `—` in the report summary). `spa_review` mean
   10.67 → 11.33.
3. ~~Multi-entity: normalized records carry no entity field~~ —
   **resolved by F4 (2026-12-27)**: `NormalizedRecord.entity` is
   additive/nullable (legacy payloads validate as not-declared), stamped
   from workbook `entity=` metadata or inventory `entity_name` (declared
   value never overwritten, never inferred). Combined tie-outs split by
   entity (`entity:<label>` check ids) so one entity's surplus cannot
   mask another's deficit; single-entity check ids are unchanged. No DB
   migration: records persist inside the extraction JSON payload.

## Wirecard regression call

`make demo-real` was **not** run: it downloads the public 2017/2018 PDFs
(network) and runs Docling/OCR; the PDFs are not committed, so it is not
hermetic. The supported hermetic regression path was run instead:
`tests/e2e/test_wirecard_synthetic.py` + `tests/e2e/test_red_flags.py` —
**19 passed, 1 skipped** (the live-container variant, infra-gated). That
suite is synthetic-input pipeline regression, not real-filing evidence.
The documented real-filing baseline (4/4 headline figures, 1/4 PRD flags,
published revenue/EBITDA per year) is pinned by an evaluation test
against `data/datasets/wirecard/real_manifest.json` and
`docs/demo/wirecard_real_result.md` so silent edits fail loudly; the
real-PDF result itself was not re-verified in this tranche. The checklist
item is ticked for the supported regression path with this note attached.

## End-to-end financial DD acceptance scenario

Hermetic, through the real ingestion registry (SQLite + in-memory
encrypted storage), agents runner (deterministic stub specialist, the
existing test double), reconciliation feed from stored extraction
payloads, portal BFF review endpoint wired to the real agents and audit
APIs in-process, and the report section builder. All ten checklist items
are asserted in `tests/diligence/evaluation/test_e2e_acceptance.py`.

Restart honesty: Postgres is not available hermetically. "Restart" is a
fresh `RunStore` rehydrated from the JSON-serialized `RunState.to_dict()`
payload through the same `_run_state_from_payload` the Postgres store
uses after fetching the row. The DB row fetch is not exercised; Postgres
rehydration remains infra-gated (checklist §4/§6 items stay unticked).

```text
fixture: synthetic-e2e-v1 (statement + TB schedule + missing audit_opinion, requested)
run_id: 01J0R0N0000000000000000001 (deal ULID generated per run by the registry)
restart method: fresh RunStore from JSON-serialized RunState.to_dict() payload
  via _run_state_from_payload (Postgres row fetch not exercised, infra-gated)
report artifact: build_diligence_section over the rehydrated diligence result
  (accepted finding + p.7 citation, proposed tie-out finding + TB citation,
  missing-period and tie-out open items, conditional/low disclosed)
tie-out expected / actual: debit 1750 vs credit 1500, difference +250 / same, fail
tests and result: tests/diligence/evaluation (16 tests) within
  evaluation + diligence + portal BFF + output section + readiness subsets:
  113 passed; Wirecard synthetic regression: 19 passed, 1 skipped (live variant)
```
