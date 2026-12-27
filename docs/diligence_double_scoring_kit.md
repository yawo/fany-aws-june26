# F1 — Independent human double-scoring kit (DD §13)

> **Pour Lu (FR).** C'est le kit à envoyer au reviewer que tu assignes
> pour F1, le dernier item §13 et une gate avant default-on. Envoie-lui
> ce fichier, la feuille `docs/diligence_double_scoring_sheet.md` et le
> case pack généré par la commande ci-dessous — **pas**
> `rubric_results.json` ni `docs/diligence_evaluation.md` (ils contiennent
> les scores déterministes ; le scoring doit être aveugle). Le repo est
> public : demande-lui explicitement de ne pas ouvrir ces fichiers avant
> d'avoir rendu sa feuille. Quand la feuille revient, suis la section
> « Adjudication » en bas de ce document.

## Purpose

The §13 rubric sample (15 synthetic cases: 5 workstreams ×
{positive, conflicting, missing-evidence}) was scored by two
deterministic code passes. That catches representation drift, not
judgment. F1 adds one **independent human** scoring of the same 15
cases, blind to the deterministic scores, then adjudicates any
disagreement. It is a P0 gate before enabling optional workstreams by
default (see `docs/diligence_release_decision.md`, follow-up F1).

Fixtures are synthetic and labelled (`synthetic-v1`, workflow
`dd-0.1`). You are judging whether each output is right, cited, graded,
honest about missing/conflicting evidence, calibrated, and traceable —
not whether synthetic numbers resemble a real deal.

## Who qualifies as reviewer

- **Independent**: not an author of the evaluation fixtures, the rubric
  scorer, or the workstream code being scored. If you wrote any of
  those, say so and stop — the point is a second pair of eyes.
- **PE / FDD-literate**: comfortable reading an adjusted-EBITDA bridge,
  net-debt/NWC mechanics, LBO sources & uses, and SPA price mechanics
  at term-sheet level. No coding required; outputs are JSON + a
  rendered report section.
- One reviewer is enough for F1. A second is welcome but not required.

## Blind protocol (please respect it — it is the whole exercise)

1. Score all 15 cases **before** seeing any deterministic score.
2. Do **not** open `tests/diligence/evaluation/rubric_results.json`,
   `docs/diligence_evaluation.md`, or the rubric table in
   `docs/diligence_release_decision.md` until your sheet is submitted.
   The repository is public, so this is an honesty protocol, not a
   technical barrier. Lu holds the key and reveals scores only at
   adjudication.
3. The case pack deliberately excludes expected headlines and scores.
   Each case gives you the seeded input (what was put in) so you can
   judge factual accuracy against it.
4. If you accidentally see a score, note it on the sheet (which case,
   when) rather than hiding it; adjudication will handle it.
5. Score what the output **does**, not what it should ideally do in a
   future version. Note improvement ideas in the comment column.

## Materials

Lu sends three files; no repo checkout or environment needed:

| File | What it is |
|---|---|
| This kit | Protocol, rubric, adjudication rules |
| `diligence_double_scoring_sheet.md` | Fillable scoring sheet (copy it, fill it, return it) |
| `f1_case_pack.json` | The 15 cases: seeded input, full typed result, rendered report section |

Case IDs, in pack order: `data_room`, `financial_dd`, `commercial_dd`,
`lbo_review`, `spa_review`, each × `positive`, `conflicting`,
`missing_evidence` (e.g. `financial_dd.conflicting`).

For each case, judge from two views in the pack:

- `result` — the typed diligence result (stages, findings with
  `source_refs` and `support_grade`, open items, conclusion status,
  workstream assessment payload).
- `report_section` — what a reader of the report actually sees
  (finding rows with citations, withheld uncited amounts, stage
  statuses, open items, conclusion/reliability disclosure).

If a claim appears in `result` but is withheld or mislabelled in
`report_section` (or vice versa), that is a finding — score it and
comment.

### For Lu: generating the case pack

From a checkout at the release commit (master `18962f9` or later;
record the exact SHA on the sheet):

```bash
uv run python - <<'PY' > f1_case_pack.json
import json
from tests.diligence.evaluation.rubric import _cases
from fany_output.diligence_section import build_diligence_section
pack = []
for c in _cases():
    r = c.run()
    pack.append({
        "case": c.case_id, "workstream": c.workstream,
        "condition": c.condition, "seeded_input": c.evidence_note,
        "result": r.model_dump(mode="json"),
        "report_section": build_diligence_section(
            r.model_dump(mode="json")).model_dump(mode="json"),
    })
print(json.dumps(pack, indent=1))
PY
```

Verified 2026-12-27: 15 cases, ~200 KB, no scores or expected
headlines in the output.

## Rubric (verbatim from DD_SKILL_PLAN_CHECKLIST.md §13)

Score each case 0–2 per dimension: `0 = fail`, `1 = partial`,
`2 = pass`. Total per case is out of 12.

| Dimension | 0 — Fail | 1 — Partial | 2 — Pass |
|---|---|---|---|
| Factual accuracy | Claim conflicts with source or calculation | Mostly right but omits a relevant qualification | Claim matches source and deterministic calculations |
| Citation support | No resolvable source or cited source does not support claim | Citation is relevant but incomplete (e.g. missing page/sheet or weak linkage) | Source resolves and directly supports the claim, with precise location where available |
| Evidence grading | Grade missing or materially misapplied | Grade plausible but rationale incomplete | Grade follows the skill definition and evidence is distinguished from judgment |
| Missing/conflicting data handling | Invents a value or suppresses conflict | Notes uncertainty but fails to state consequence/open item | Marks not assessed or disputed, explains impact, and requests specific evidence |
| Conclusion follows evidence | Recommendation/status is unsupported or overconfident | Direction is plausible but not calibrated to evidence limits | Conclusion is proportionate to evidence, confidence, and unresolved exceptions |
| Audit/reproducibility | Cannot reconstruct who/what produced the finding | Partial lineage or version information | Actor, run, skill/rules version, inputs, review changes, and sources are traceable |

Scoring notes:

- **Missing-evidence cases**: correct refusal (blocked/not-assessed,
  specific evidence requested, nothing invented) earns full marks on
  handling/conclusion/audit. There is no precise citation to award, so
  a 1 on citation support / evidence grading can be the honest score —
  judge whether the output *claims* more support than it has.
- **Evidence grading**: FDD/SPA support grades derive from provenance
  (precise document citation = B, the register ceiling; system-only
  refs = C; uncited/assumption = D). A B where you would want A-grade
  reconciliation proof is by design; a grade stronger than the cited
  provenance is a scoring issue.
- **Critical dimensions** are factual accuracy, citation support, and
  missing/conflicting handling. **A 0 on any critical dimension is a
  critical zero**: it blocks default-on until resolved (see
  Adjudication), whatever the case total. Flag it in your comment.
- Record a one-line rationale per case in the comment column,
  especially for any 0 or 1. "Looks fine" is not a rationale.
- Add a confidence per case (low / medium / high). Low confidence is
  useful signal, not a failure.

## Time estimate

~2–3 minutes per case once oriented, plus ~10 minutes reading this
kit: **45–60 minutes total**. If a case takes much longer, that itself
is signal — note where you got stuck in the comment.

## Submission

Return the filled sheet to Lu (file or PR against
`docs/diligence_double_scoring_sheet.md` — Lu's preference). Include
your name/role, date, the case-pack commit SHA Lu gave you, and the
blind-protocol attestation at the top of the sheet. Do not edit scores
after seeing the deterministic results; adjudication notes go in a
separate section.

## Adjudication (Lu, after the sheet returns)

1. Reveal the deterministic scores
   (`tests/diligence/evaluation/rubric_results.json`) and compare
   case by case, dimension by dimension.
2. **Discussion required** when any of these holds:
   - case totals differ by **more than 2 points**;
   - any **critical dimension** (factual accuracy, citation support,
     missing/conflicting handling) differs at all;
   - the human scored a **critical zero** anywhere;
   - a workstream human mean falls **below 10/12**.
3. For each flagged item, decide together which score stands and why:
   reviewer misread, rubric wording ambiguity (update the wording),
   deterministic scorer blind spot (new follow-up), or real product
   defect (new follow-up, blocks default-on if critical).
4. Record the outcome in `docs/diligence_evaluation.md`: reviewer
   (name/role, independence statement), date, commit SHA, human scores
   table, disagreements and resolutions, rubric wording changes.
5. **F1 is complete when**: the filled sheet is archived (repo or
   linked from the evaluation doc), the adjudication note is recorded,
   and the §13 checklist item "Reviewers score independently on an
   initial overlap sample…" is ticked with that evidence. Update the
   F1 row in `docs/diligence_release_decision.md` to closed.
6. **Escalation**: a confirmed critical zero or a workstream mean
   below 10/12 keeps default-on blocked. Open a follow-up in the
   release-decision register with owner and remediation, fix, re-run
   the rubric, and re-score the affected cases (blind again if the
   reviewer has not seen the new deterministic scores).
