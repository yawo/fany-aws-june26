# Confidence model (AGENTS_05)

> Owned by AGENTS_05. The adjusted-financials contract carries a single
> `confidence` field plus a `components[]` breakdown so the aggregation is
> explainable (EU AI Act posture: every component weight is recorded on the
> audit trail).

## Formula

```
overall = (w_agent * agent_conf + w_rule * rule_conf + w_dq * dq) / (w_agent + w_rule + w_dq)
```

- `agent_conf` — mean of specialist self-reported confidences. A **failed**
  specialist contributes `0.0` with **full weight kept**, so a single failure
  lowers overall confidence rather than redistributing its mass to survivors
  (a failure must never inflate the survivors' share).
- `rule_conf` — mean confidence across the rule outputs (AGENTS_04
  `Adjustment`/`Flag.confidence`) feeding the run. An empty rule set degrades
  to a neutral `0.8`: rules neither boost nor sink confidence when they
  contributed nothing.
- `dq` — data-quality signal: the mean of `data_quality_signal` over the
  graph slice's `LineItem` nodes (extractor confidence `ifrs_confidence`
  multiplied by a `0.9` recency penalty when `source_document_ulid` is
  absent). Mirrors `fany_rules.confidence.data_quality_signal` but averaged
  across the deal so one bad extraction does not sink the whole run.

## Default weights

| Component        | Weight |
| :--------------- | -----: |
| agent            |    0.5 |
| rule             |    0.3 |
| data_quality     |    0.2 |

Weights are tunable per-deal via the runner context (the router accepts a
`weights` override). The final, normalised weights (after dividing by the sum)
are recorded in `AdjustedFinancials.components[]` so the audit trail shows
exactly what contributed to the headline number.

## Component breakdown record

Each entry in `components[]` is:

```json
{
  "component": "agent",
  "value": 0.72,
  "weight": 0.5,
  "contributed": 0.36
}
```

`value` is the raw component score, `weight` the normalised weight, and
`contributed = value * weight` — the piece of the overall confidence this
component supplied. AGENTS_08 surfaces this verbatim in the audit trail.

## Partial-failure behaviour

When one or more specialists fail (`AgentResult.status == "failed"`):

- the run status is `partial` (not `completed`),
- the failed specialists contribute `0.0` to `agent_conf` with full weight,
- overall confidence is reduced accordingly,
- the failure is recorded in `failed_agents[]` and emitted as an
  `agent.failed` audit event on the bus.

This satisfies AGENTS_05: "Failures of a single specialist must not crash the
run; mark partial + lower overall confidence."

## Resumability interaction

A resumed run re-uses the LangGraph checkpoint: specialists that already
produced an `AgentResult` are skipped (no re-dispatch), so the finalise node
never double-counts adjustments/flags. Confidence is recomputed from the
gathered results (including previously-collected ones), so the headline
confidence is stable across a resume.
