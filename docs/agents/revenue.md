# Revenue recognition specialist

> AGENTS_06 specialist. File: `services/agents/src/fany_agents/specialists/revenue.py`.
> Cited standard: **IFRS 15** (Revenue from Contracts with Customers) + **IAS 24** (Related Party Disclosures).

## Detection focus

Booking policies, milestone billing, channel stuffing, related-party revenues
(PRD Layer 3 table).

## Signals it looks for

| Signal | Source | Detection | Output |
| :-- | :-- | :-- | :-- |
| Related-party revenue concentration | Rule `cfi.revenue.related_party_concentration` + `extra.related_party_amount` | rule flag aggregated + enriched with verbatim footnote quote | flag `related_party_concentration` |
| Related-party revenue add-back | LineItem `extra.related_party_amount` > 5% of revenue | specialist-only adjustment (remove from normalised revenue until arm's-length confirmed) | adjustment `delta=-related_party_amount` |
| Revenue vs cash-flow growth divergence | LineItem `extra.prior_value` on Revenue + CashFlowFromOperatingActivities | specialist-only: revenue growth minus OCF growth > 15pp | flag `revenue_cashflow_divergence` |
| Milestone billing | Rule `cfi.revenue.milestone_billing` | rule flag aggregated | flag `revenue_recognition_timing` |
| Channel stuffing (inventory build) | Rule `cfi.revenue.channel_stuffing` | rule flag aggregated | flag `channel_stuffing` |

## LLM routing strategy

- `judgment` — reasoning over the revenue-vs-cashflow divergence (PRD anomaly detection).
- `critical_flag` — only when related-party share ≥ 25% of revenue (highest-stakes flag,
  potential revenue recognition fraud).

## References

- IFRS 15 — Revenue from Contracts with Customers.
- IAS 24 — Related Party Disclosures.
- CFI — `CFI-REV-2.1` (related-party concentration), `CFI-REV-2.2` (milestone billing),
  `CFI-REV-2.3` (channel stuffing).
