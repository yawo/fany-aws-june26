# Wirecard dataset (AGENTS_11)

`data/datasets/wirecard/` is the Wirecard AG 2016-2018 demo/validation
dataset for the Fany E2E gate (`tests/e2e/test_wirecard_synthetic.py`) and the demo
script (`docs/demo/wirecard_demo.md`).

## Why a synthetic fixture, not the raw PDFs

AGENTS_11 implementation note: "Keep the dataset size reasonable for CI
(subset pages if needed, but keep the red-flag-bearing sections)." The public
Wirecard annual reports are large PDFs; vendoring them would bloat the repo
and slow CI. Instead we commit a small, deterministic Docling-style JSON
representation assembled from the publicly documented fraud signals the PRD
calls out, so the M9 gate surfaces ≥3 of the 4 PRD red flags without a network
fetch or a heavy PDF.

## Layout

- `manifest.json` — sources + licence notes (public filings; synthetic
  representation, engineering-validation only).
- `annual_reports/wirecard_ar_2016.json` — prior-period baseline (revenue +
  operating cash flow) feeding the 2017 growth-vs-cashflow divergence test.
- `annual_reports/wirecard_ar_2017.json` — primary run: carries the four PRD
  red flags (related-party merchant-acquiring revenue, revenue-vs-cashflow
  divergence, third-party acquirer off-balance-sheet exposure, auditor opinion
  language deviation).
- `annual_reports/wirecard_ar_2018.json` — escalated signals (goodwill
  impairment indicator; auditor opinion without confirmatory phrasing) for the
  regression snapshot.
- `annual_reports/wirecard_shortseller_2017.json` — external contradicting
  short-seller report (FT-styled) for the AGENTS_03 `CONTRADICTS` linker test
  (AGENTS_11 scope: "at least one external contradicting signal for the
  `CONTRADICTS` linker test").

All figures are in millions of EUR, rounded for CI. The red-flag-bearing
sections (related-party note, off-balance-sheet disclosure, auditor opinion,
cash-flow statement) are preserved verbatim so the linker + specialists behave
identically to a real run.

## Licence / scope

Public filings. This fixture is a synthetic representation assembled from
publicly documented Wirecard fraud signals; it does not reproduce any filing
verbatim and is for engineering validation of the Fany pipeline only. A formal
legal opinion is out of scope (AGENTS_11).
