# Fany — Output citations (AGENTS_09)

> EU AI Act evidence artifact (Art. 12 record-keeping + Art. 13 transparency).
> Documents how every number in a rendered PDF is citeable to an audit trail
> entity, and how a reader resolves it back to a source document.

## Principle

PRD Layer 3 + AGENTS_09: "Every number in the PDF must be citeable to an audit
trail entity (render footnote-style refs)." A PE MD must be able to defend any
figure in the one-page or analysis pack back to the source filing page that
produced it.

## How a number gets a citation

1. **Upstream produces an auditable entity.** Every adjustment, flag, model
   run, and adjusted-financials snapshot carries a ULID (the canonical id
   scheme, `packages/fany-config/ids.py`). Producers (AGENTS_04/05/06/07)
   emit an `AuditEvent` to the `fany:audit` Redis stream with that ULID as
   `output_ref` and the upstream entity/document ULIDs in `source_refs`.
2. **The output layer assembles the context.** `OutputPackService` reads the
   `AdjustedFinancials` (AGENTS_05/06) + DCF/LBO results (AGENTS_07) + coverage
   map (AGENTS_01) + audit export (AGENTS_08) and builds an `OutputContext`.
   Each numeric field on the context's `EBITDABridge`, `AdjustmentRow`,
   `RedFlagRow`, `ModelSection`, and `DealSignal` carries a `Citation`
   (`{entity_ulid, label}`).
3. **The renderer emits footnote-style refs.** `PackRenderer._cite()` registers
   each citation and returns a superscript `[n]` marker placed next to the
   rendered number. The footnotes block at the end of each PDF lists
   `[n] label — audit entity {entity_ulid}` and notes they are "resolvable via
   `GET /audit/trace/{entity_ulid}`".

## What is cited

| PDF section | Number | Citation entity |
| :-- | :-- | :-- |
| One-page metrics | Reported EBITDA | `adjusted_financials` run id |
| One-page metrics | Adjusted EBITDA | `adjusted_financials` run id |
| One-page top-3 flags | Est. impact | the flag's ULID |
| One-page valuation | DCF equity value | the DCF `model.run` ULID |
| Analysis pack bridge | Each step delta | the adjustment ULID |
| Analysis pack adjustment log | Δ amount | the adjustment ULID |
| Analysis pack red flags | Est. impact | the flag ULID |
| Analysis pack model | Equity value / IRR | the model run ULID |

## Resolution path

A reader (or the AGENTS_10 portal) resolves a citation by:

```
GET /audit/trace/{entity_ulid}      # AGENTS_08
→ ProvenanceTrace { chain[], source_documents[], audit_events[] }
```

The walker follows `input_ref` / `output_ref` / `source_refs` hops from the
queried entity back to the source document node (with page + bbox + quote
when the graph client is available). Hermetic tests assert the chain is
complete from audit rows alone (`tests/audit/test_trace.py`).

## Test coverage

`tests/output/test_citations.py` asserts:

- every rendered number has a non-empty citation (`rendered.citations`);
- the footnotes block renders in both PDFs ("Citations" + "/audit/trace");
- citation ULIDs point at real audit-trail entities (adjustment/flag/run ULIDs
  from the input contracts);
- the audit ref carries a resolvable `/audit/export/{deal_id}/download` URL.

The live `GET /audit/trace/{entity_ulid}` resolution is exercised end-to-end
in the AGENTS_11 Wirecard run (`tests/e2e/test_audit_completeness.py`).
