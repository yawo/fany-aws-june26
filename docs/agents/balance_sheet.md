# Balance sheet quality specialist

> AGENTS_06 specialist. File: `services/agents/src/fany_agents/specialists/balance_sheet.py`.
> Cited standards: **IAS 36** (Impairment of Assets), **IFRS 16** (off-balance-sheet), **IFRS 7** (risk disclosures).

## Detection focus

Goodwill impairment signals, asset valuation, off-balance-sheet exposures
(PRD Layer 3 table).

## Signals it looks for

| Signal | Source | Detection | Output |
| :-- | :-- | :-- | :-- |
| Goodwill impairment risk | Rule `cfi.balance_sheet.goodwill_impairment_signal` | rule flag aggregated + goodwill/equity ratio attached | flag `goodwill_impairment_risk` |
| Goodwill-to-equity impairment indicator | Goodwill / EquityAttributableToShareholders | specialist-only: ratio ≥ 30% (high), ≥ 50% (critical) | flag `goodwill_impairment_risk` (IAS 36 indicator) |
| Off-balance-sheet exposure | Rule `cfi.balance_sheet.off_balance_exposure` | rule flag aggregated | flag `off_balance_sheet` |
| Undisclosed third-party / contingent exposure | Footnote/Disclosure/ExternalSignal text containing contingent / off-balance / third-party / acquirer / guarantee / undisclosed | specialist-only (PRD Wirecard signal: third-party acquirer exposure) | flag `off_balance_sheet` |

## LLM routing strategy

- `judgment` — goodwill impairment indicator reasoning when ratio is high (30–50%).
- `critical_flag` — only when goodwill/equity ≥ 50% (likely impairment; the highest-stakes flag).

## References

- IAS 36 — Impairment of Assets (impairment indicators + CGU recoverable amount).
- IFRS 16 — right-of-use assets vs pre-IFRS 16 operating leases.
- IFRS 7 — financial risk disclosures (contingent liabilities).
- CFI — `CFI-BS-4.x` (balance-sheet family).
