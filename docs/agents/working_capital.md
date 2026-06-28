# Working capital specialist

> AGENTS_06 specialist. File: `services/agents/src/fany_agents/specialists/working_capital.py`.
> Cited standards: **IFRS 15** (DSO), **IFRS 9** (factoring / derecognition), **IAS 2** (inventories).

## Detection focus

DSO/DIO/DPO trends, factoring detection, covenant manipulation (PRD Layer 3
table).

## Signals it looks for

| Signal | Source | Detection | Output |
| :-- | :-- | :-- | :-- |
| DSO sharp deterioration | LineItem `extra.prior_value` on TradeReceivables + Revenue | specialist-only: current DSO minus prior DSO > 15 days **and** > 25% relative | flag `dso_deterioration` |
| Factoring (with/without recourse) | LineItem `extra.factored` / `extra.factoring_recourse` | specialist-only: covenant + derecognition assessment | flag `factoring` |
| DPO stretch | Rule `cfi.working_capital.dpo_stretch` | rule flag aggregated + DPO metric attached | flag `dpo_stretch` |
| Inventory build | Rule `cfi.working_capital.inventory_build` | rule flag aggregated + DIO metric attached | flag `inventory_build` |
| Channel stuffing | Rule `cfi.revenue.channel_stuffing` (overlaps revenue) | rule flag aggregated | flag `channel_stuffing` |

## Metrics computed from the graph

The specialist computes the working-capital metrics directly from the graph
slice (AGENTS_06 implementation note):

- **DSO** = TradeReceivables / Revenue × 365
- **DIO** = Inventories / COGS × 365
- **DPO** = TradePayables / COGS × 365

Each rule flag in the specialist's domain is enriched with the computed metric
value in its `recommended_verification` so the analyst sees the number the rule
fired on.

## LLM routing strategy

- `judgment` — DSO trend reversal reasoning.
- `critical_flag` — not used (working-capital flags are high but not critical-severity by default).

## References

- IFRS 15 — revenue recognition timing (DSO).
- IFRS 9 — derecognition + factoring recourse.
- IAS 2 — inventories.
- CFI — `CFI-WC-3.x` (working-capital family).
