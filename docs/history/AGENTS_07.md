# AGENTS_07 — Financial Models (Layer 5)

> Depends on: `AGENTS_05/06` (adjusted financials), `AGENTS_00`.
> PRD decision: Build thin on licensed data (Category 2). DCF ~200 lines, LBO ~400 lines. Damodaran datasets for WACC inputs.

## Goal

DCF and LBO models populated automatically from adjusted financials (AGENTS_06 output) with
documented assumptions, three scenarios (base/upside/downside), Excel export, and Damodaran
market-data inputs. Per PRD: "do not build the DCF before the adjusted financials engine works."

## Scope

**In**
- `services/models/`:
  - `dcf.py`: free cash-flow projection from adjusted financials, WACC from Damodaran, terminal value, sensitivity on growth/discount.
  - `lbo.py`: sources & uses, debt schedule, IRR at proposed entry price, three scenarios.
  - `damodaran_loader.py`: ingests Damodaran public datasets (risk-free rate, ERP, sector betas) into a versioned local cache (`data/datasets/damodaran/`).
  - `damodaran_refresh.py`: arq-scheduler job (cron from `DAMODARAN_REFRESH_CRON`, default monthly) that re-fetches Damodaran datasets, detects changes via checksum, and creates new versioned snapshots. Writes refresh audit event. Uses arq-scheduler container from AGENTS_00. Env: `DAMODARAN_REFRESH_CRON="0 0 1 * *"`, `DAMODARAN_URL`, `DAMODARAN_TIMEOUT`, `ARQ_SCHEDULER_ENABLED`.
  - `excel_export.py`: produces `.xlsx` with assumptions, schedules, scenario outputs.
  - `POST /models/dcf?deal_id=...` and `/models/lbo?deal_id=...`; `GET /models/{run_id}/excel`.
- Assumptions log: every assumption (growth rate, WACC components, exit multiple) recorded with rationale + source; emitted to audit trail (AGENTS_08).
- Scenario narrative: one paragraph per scenario explaining the single driving assumption (PRD Layer 2 §Financial model).

**Out**
- Market-data licensing (Bloomberg/Refinitiv) — year two.
- Model UI/sensitivity simulator (AGENTS_10 portal embeds results; AGENTS_09 renders in analysis pack).
- Arq scheduler infra (owned by AGENTS_00; this agent registers jobs).

## Dependencies

- `AGENTS_05` adjusted-financials contract (`AdjustedFinancials`).
- `AGENTS_00` for obs/config.
- Damodaran public datasets (download script, no API key).

## Contracts you publish

- `DCFResult {equity_value, enterprise_value, wacc, components, scenarios[], assumptions[]}`.
- `LBOResult {irr, moic, scenarios[], debt_schedule, assumptions[]}`.
- Excel export schema (sheets: Assumptions, DCF, LBO, Scenarios).

## Implementation notes

- Keep DCF ≤ ~200 lines of core logic; LBO ≤ ~400 (PRD guidance — don't gold-plate).
- Excel via `openpyxl`; formulas live where a VP expects them (so they can extend).
- Damodaran loader is a periodic refresh job; version the dataset snapshot and cite it in assumptions.
- No false precision: clearly label inputs derived vs reported.

## Success criteria

- `/models/dcf` on a fixture deal returns a sane equity value with WACC components traceable to Damodaran snapshot version.
- `/models/lbo` returns IRR + MOIC for three scenarios; debt schedule balances (sources=uses).
- Excel export opens in LibreOffice/Excel with the four sheets; assumptions sheet cites Damodaran snapshot.
- Every assumption has a rationale + source ref in the audit trail.
- Sensitivity: changing the driving assumption by ±10% moves the output as expected (sanity test).
- **Damodaran refresh**: job runs successfully (manual trigger or scheduled), creates versioned snapshot under `data/datasets/damodaran/vYYYYMMDD/`, logs checksum delta, and audit event emitted.

## Tests

- `tests/models/test_dcf.py`: known inputs → expected equity value within tolerance.
- `tests/models/test_lbo.py`: sources=uses; IRR matches a hand-computed fixture.
- `tests/models/test_scenarios.py`: base/upside/downside differ and each has a narrative.
- `tests/models/test_damodaran.py`: loader ingests a tiny fixture dataset → WACC components resolvable.
- `tests/models/test_excel_export.py`: export file has expected sheets + a formula cell evaluates.
- `tests/models/test_assumptions_audit.py`: assumptions emitted to audit bus.
- `tests/models/test_damodaran_refresh.py`: refresh job creates new versioned snapshot; checksum change detection works; retry on transient failure; audit event written.

## Definition of done

DCF + LBO produce defensible, assumption-documented outputs from adjusted financials, Excel export works, Damodaran inputs versioned, and AGENTS_09 can render model results in the analysis pack.
