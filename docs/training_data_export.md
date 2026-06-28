# Training Data Export Format (AGENTS_04 — future Unsloth SFT)

> Status: **Design now, run month 18+** (AGENTS_04 Scope §Out). Gated behind
> `TRAINING_EXPORT_ENABLED=false` until then.
> Consumer: a future Unsloth supervised fine-tuning run that learns to reproduce
> Fany's adjustment/flag decisions from graph context.

## 1. Goal

Turn AGENTS_08's audit trail of rule firings into a supervised fine-tuning corpus. Each
example is one rule firing: given (graph slice + rule context) as input, predict
(adjustment/flag decision + rationale) as output. The model being fine-tuned is the
specialist-agent judgment layer (AGENTS_06), not the deterministic rules engine itself;
the rules engine provides the *labels*.

## 2. Endpoint

`POST /rules/export-training?deal_id=...` → JSONL stream. Gated by
`TRAINING_EXPORT_ENABLED=false`; when disabled the endpoint returns `503` with a
message pointing at this doc and the month-18 unlock.

## 3. Record schema (one JSONL line per firing)

```json
{
  "id": "01J0TRAIN...",
  "deal_id": "01J0DEAL...",
  "rule_id": "cfi.expense.add_back.one_off",
  "rule_version": "1.0.0",
  "input": {
    "graph_slice": {
      "nodes": [
        {"ulid": "01J0LINE...", "label": "LineItem", "canonical_ifrs": "OperatingExpense",
         "value": 1200000.0, "currency": "EUR", "extra": {"tag": "one_off", "one_off": true},
         "source_document_ulid": "01J0DOC...", "page": 7}
      ],
      "edges": []
    },
    "rule_context": {
      "name": "One-off expense add-back",
      "ifrs_ref": "IAS 1.99",
      "cfi_ref": "CFI-EBITDA-1.2",
      "condition_yaml": "..."
    }
  },
  "output": {
    "kind": "adjustment",
    "line_item_ulid": "01J0LINE...",
    "delta_amount": -1200000.0,
    "rationale": "Non-recurring operating expense; add back to normalised EBITDA (IAS 1.99).",
    "confidence": 0.87,
    "ifrs_ref": "IAS 1.99",
    "source_refs": ["01J0LINE...", "01J0DOC..."]
  },
  "feedback": {
    "decision": "confirmed",
    "analyst_id": "analyst-7",
    "reason": "Correctly identified a one-off restructuring charge."
  }
}
```

### 3.1 Field semantics

- `input.graph_slice` — the minimal subgraph the rule read (the same `input_refs` the
  audit event recorded). Serialized as plain nodes + edges so it is model-tokenisable.
- `input.rule_context` — the human-readable rule identity + the verbatim condition YAML
  the engine evaluated. Lets the model learn rule shape, not just memorise ids.
- `output.kind` — `adjustment` or `flag`.
- `output` — the exact `Adjustment`/`Flag` the rule produced (the label the model must
  reproduce).
- `feedback` — the AGENTS_08 practitioner verdict on this firing, when present. Lets the
  SFT corpus weight confirmed examples above unconfirmed ones, and to drop `rejected`
  examples entirely (or use them as negative samples).

## 4. Determinism + provenance

- The export is reproducible: re-running it over the same audit trail produces the same
  JSONL byte-for-byte (sorted by `(rule_id, rule_version, deal_id)`).
- Every `input.graph_slice` node carries `source_document_ulid` + `page` so the
  training corpus is itself defensible back to source — a requirement for any model
  that will be deployed under EU AI Act oversight.

## 5. Unlock checklist (month 18)

1. AGENTS_08 audit trail has ≥ N confirmed firings across ≥ M deals.
2. Legal sign-off on exporting (anonymised) graph slices for fine-tuning.
3. Flip `TRAINING_EXPORT_ENABLED=true` + add a retention policy for the JSONL store.
4. Wire the export into the Unsloth trainer config (out of scope for this design).
