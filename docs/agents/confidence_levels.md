# Specialist confidence levels (AGENTS_06)

> Owned by AGENTS_06. Evidence artifact for the AGENTS_11 EU AI Act compliance pack
> (Art. 13–15: transparency + human oversight + accuracy). This document explains
> how each specialist computes its self-reported confidence, what signals raise or
> lower it, and the documented nondeterminism tolerance.

## Confidence calculation

Every specialist returns an `AgentResult.confidence` in `[0, 1]`. The harness
`aggregate_confidence` node (AGENTS_05) combines it with rule confidence +
data-quality signals into the headline `AdjustedFinancials.confidence`
(`docs/confidence_model.md`). Per specialist, the self-reported confidence is:

- the **mean confidence of the adjustments and flags the specialist emitted**,
  clamped to `[0, 1]`;
- **lowered to 0.7** when the specialist was routed rule outputs in its domain
  but produced no flags/adjustments itself (a no-firing-on-owned-rules signal
  that something was either clean or missed);
- **raised toward 0.85** when the underlying metrics could actually be
  computed from the graph (e.g. working capital DSO/DIO/DPO all present).

A specialist that **fails** returns `confidence = 0.0` with `status="failed"`
and the harness keeps its full weight in the aggregate (a failure must never
inflate the survivors' share — `docs/confidence_model.md`).

## Per-agent confidence bands

| Agent | Default no-firing | Owns rule outputs | Critical path |
| :-- | :--: | :-- | :-- |
| Revenue recognition | 0.8 / 0.7 | related-party concentration, milestone billing, channel stuffing | `critical_flag` when related-party share ≥ 25% |
| Expense normalisation | 0.8 / 0.7 | one-off / disposal / impairment / restructuring / stock-comp / R&D / fair-value add-backs | not used |
| Working capital | 0.7 + 0.05 per computable metric | DSO deterioration, factoring, inventory build, DPO stretch | not used |
| Balance sheet quality | 0.8 / 0.7 | goodwill impairment risk, off-balance-sheet exposure | `critical_flag` when goodwill/equity ≥ 50% |
| Management integrity | 0.8 / 0.7 | auditor change, related-party concentration | `critical_flag` when narrative gap ≥ 20pp |

## Signals that affect confidence

- **Data quality** — inherited from the graph slice: `ifrs_confidence` on the
  matched LineItem + a recency penalty when `source_document_ulid` is absent
  (mirrors `fany_rules.confidence.data_quality_signal`).
- **Rule confidence** — rule outputs carry their own `confidence`
  (AGENTS_04 `confidence_weight` × data quality); specialists carry it straight
  through into their aggregated flag/adjustment.
- **Metric computability** — a specialist that can compute its core metric
  (DSO, goodwill/equity, ...) reports higher confidence than one operating on
  rule outputs alone.
- **LLM verdict** — when `fany_llm.judgment` / `critical_flag` is used, the
  verdict contributes to confidence indirectly: it gates the highest-severity
  flag (`critical_flag` is only invoked for the highest-stakes flags per the
  PRD routing strategy).

## Reproducibility + nondeterminism tolerance

AGENTS_06 requires: "Reproducible: same inputs + same LLM seed → same outputs
(within documented nondeterminism tolerance; record where nondeterministic)."

- **Rule-driven detection is fully deterministic**: a fixed graph slice +
  fixed rule outputs produce byte-identical specialist flags/adjustments. The
  only nondeterminism is the LLM judgment path.
- **LLM calls are reproducibility-recorded**: every `fany_llm` call records a
  SHA-256 hash of `(category, via, prompt, response)` on the
  `AgentResult.source_refs` list (`fany_agents.specialists.base.llm_judgment`).
  The prompt is deterministic given the graph slice, so a seeded LLM
  (temperature 0) yields the same hash on re-run.
- **Nondeterminism tolerance**: with `temperature=0` the LLM verdict is
  expected to be stable across runs for the same prompt; a re-run that
  produces a different verdict is recorded as a distinct hash on the
  `AgentResult` and surfaced for human review (AGENTS_08 audit trail).
- **LLM failures degrade, never crash**: an LLM exception returns an empty
  response with `via="error"` recorded on the hash; the specialist decides
  whether to emit the flag on the deterministic evidence alone.

## Human oversight (EU AI Act Art. 14)

Every flag carries a `recommended_verification` — a concrete next step for the
human analyst (PRD red-flags report requirement). This is the human-oversight
surface: the system surfaces the anomaly + the evidence + the next step, and
the analyst confirms, rejects, or modifies it (feeding back via AGENTS_08 →
AGENTS_04's feedback endpoint).
