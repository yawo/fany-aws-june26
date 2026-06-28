# Management integrity specialist

> AGENTS_06 specialist. File: `services/agents/src/fany_agents/specialists/management.py`.
> Cited standards: **ISA 560** (Subsequent Events / auditor change), **ISA 240** (fraud), **IAS 24** (related party).

## Detection focus

Narrative vs numbers consistency, auditor change signals, related-party flags
(PRD Layer 3 table). Cross-checks MD&A narrative numbers against reported
numbers using the edges AGENTS_03's linker established (QUALIFIES / EXPLAINS /
REFERS_TO between ManagementStatement and LineItem nodes).

## Signals it looks for

| Signal | Source | Detection | Output |
| :-- | :-- | :-- | :-- |
| Narrative vs numbers inconsistency | ManagementStatement linked to Revenue/Profit, `extra.prior_value` on the LineItem | specialist-only: parsed growth claim vs reported growth, gap ≥ 10pp | flag `narrative_numbers_inconsistency` |
| Auditor change | Rule `cfi.management.auditor_change` | rule flag aggregated + qualifying footnote quote | flag `auditor_change` |
| Auditor language deviation | Footnote/Disclosure text mentioning auditor/audit that lacks standard confirmatory phrasing | specialist-only (PRD Wirecard signal: auditor footnote language deviating from standard phrasing) | flag `auditor_language_deviation` |
| Related-party concentration | Rule `cfi.revenue.related_party_concentration` (overlaps revenue) | rule flag aggregated | flag `related_party_concentration` |

## LLM routing strategy

- `judgment` — narrative consistency + auditor language reasoning.
- `critical_flag` — only when a narrative contradiction gap ≥ 20pp (potential misstatement).

## References

- ISA 560 — Subsequent Events (auditor change, restatement risk).
- ISA 240 — fraud considerations (narrative vs numbers).
- ISA 700 — auditor's opinion language.
- IAS 24 — related-party disclosures.
- CFI — `CFI-MGMT-5.1` (auditor change).
