# Expense normalisation specialist

> AGENTS_06 specialist. File: `services/agents/src/fany_agents/specialists/expense.py`.
> Cited standards: **IAS 1.99** (one-off add-backs), **IFRS 16** (Leases), **IAS 38** (Intangibles).

## Detection focus

One-off items, D&A policy, lease capitalisation (IFRS 16), R&D capitalisation
vs expensing (PRD Layer 3 table).

## Signals it looks for

| Signal | Source | Detection | Output |
| :-- | :-- | :-- | :-- |
| One-off / disposal / impairment / restructuring / stock-comp / R&D / fair-value add-backs | Rule `cfi.expense.add_back.*` | rule adjustment aggregated + enriched with verbatim footnote quote | adjustment `delta` (negative) |
| IFRS 16 lease capitalisation inconsistency | RightOfUseAssets vs LeaseLiability mismatch | specialist-only: ROU present without lease liability (or vice versa) | flag `lease_capitalisation_inconsistency` |
| R&D capitalisation vs expensing | CapitalisedDevelopmentCosts `extra.prior_value` growth > 25% while R&D expense flat | specialist-only: earnings-management signal | flag `rd_capitalisation_policy` |

## LLM routing strategy

- `judgment` — IFRS 16 lease mismatch + IAS 38 R&D capitalisation policy reasoning.
- `critical_flag` — not used (expense normalisation is not the highest-stakes flag surface).

## References

- IAS 1.99 — presentation of one-off items in normalised EBITDA.
- IFRS 16 — Leases (right-of-use assets + lease liabilities).
- IAS 38 — Intangible Assets (development cost recognition criteria).
- CFI — `CFI-EBITDA-1.x` (add-back family).
