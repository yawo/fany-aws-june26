# DD §13 evaluation suite — SYNTHETIC fixtures

Everything in this package is **synthetic and anonymized**: hand-built
numbers for a fictional target ("Project Synthetic"), preserved by
workflow version (`synthetic-v1` fixtures against workflow `dd-0.1`,
skill `0.1.0`, reconciliation `recon-v1`) so regressions can be compared
across releases. Results here prove deterministic behaviour over known
inputs only. They are **not** evidence of real-world extraction accuracy
and must never be cited as such (DD_SKILL_PLAN §7). The real-document
regression is the Wirecard path, tracked separately in
`docs/diligence_evaluation.md`.

## Layout

- `synthetic_fixtures.py` — labelled synthetic builders and hand-calculated
  expectations (bridge, tie-out differences, seasonal totals, bottom-up).
- `test_evaluation_cases.py` — missing documents, conflicting statements,
  multi-entity, seasonality, commercial plan gaps, SPA price mechanics,
  factuality vs source refs, blocked/success per workstream, determinism,
  replay/version diff, documented Wirecard baseline constants.
- `rubric.py` + `rubric_results.json` — finding-quality rubric: every
  implemented workstream × {positive, conflicting, missing-evidence},
  0–2 on six dimensions, scored by two independent deterministic passes
  (typed object vs serialized JSON/report). Not human double review.
- `test_rubric.py` — coverage, no critical zeros, mean ≥ 10/12 per
  workstream, scorer agreement, committed results match computed scores.
- `test_e2e_acceptance.py` — hermetic end-to-end financial DD acceptance
  scenario (`synthetic-e2e-v1`) through the real registry, runner,
  reconciliation feed, portal BFF review endpoint, agents/audit APIs and
  report section, with a simulated restart (fresh store rehydrated from
  the persisted payload; the Postgres row fetch is not exercised).

## Running

```text
uv run pytest tests/diligence/evaluation -q
```

Deterministic, no network, no LLM. Regenerate rubric results after an
intentional behaviour change with
`python -m tests.diligence.evaluation.rubric` and review the diff like a
golden file; bump the fixture version instead of rewriting history when
an expected outcome changes on purpose.
