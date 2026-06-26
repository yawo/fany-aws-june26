# AGENTS_04 — Rules Engine (Layer 4)

> Depends on: `AGENTS_00`, `AGENTS_02` (graph schema), `AGENTS_03` (entities/edges).
> PRD decision: Build & own (Category 1). Sources: CFI base rules, SEC/ESMA literature, practitioner feedback loop. "If required build a DSL with OCaml or equivalent, but analyze."

## Goal

A versioned, auditable rules engine that ingests graph entities from AGENTS_02/03, fires
adjustment and flag rules, and emits structured `Adjustment` + `Flag` records (with rule id,
rule version, confidence, cited standard) consumed by AGENTS_06 (adjusted financials) and
AGENTS_09 (output). Includes a feedback schema that lets AGENTS_08 write back practitioner
validation/rejection, bumping the rules version.

## Scope

**In**
- **DSL analysis (M4 blocking gate)**: write `docs/rules_dsl_decision.md` comparing (a) pure-Python rule functions with declarative YAML front-matter, (b) OCaml DSL + interpreter. Recommend one based on auditability + iteration speed + EU AI Act explainability. Default unless OCaml wins clearly: **Python DSL with declarative YAML manifests**. The recommendation must be justified; do not build OCaml "if required" without evidence. **This analysis must be delivered and reviewed before any rule implementation begins.**
- Rules store `services/rules/`:
  - `Rule {id, version, name, ifrs_ref, cfi_ref?, condition (DSL), action: {type: adjustment|flag, target_line_item, delta?, impact_estimate?, confidence_weight}, rationale, source}`.
  - Versioned, immutable; new versions are new rows; `active` set per release.
- Rule pack "CFI base" (~60–80 rules): seed from public CFI adjustment framework into `data/rules/cfi/` as YAML manifests. Ship a representative subset (≥15) for the demo; document the rest as a backlog.
- SEC/ESMA ingestion: parser for SEC comment letters (XML/HTML from EDGAR) and ESMA enforcement decisions → rule candidates with `source` provenance and `status=draft` for human review.
- Execution engine: `POST /rules/run?deal_id=...` → loads active ruleset, evaluates against graph, returns `Adjustment[]` + `Flag[]`.
- Feedback schema: `POST /rules/feedback` accepts `{rule_id, rule_version, decision: confirmed|rejected|modified, reason, analyst_id, deal_id}` → writes to `rule_feedback` and publishes `feedback.received` event to Redis stream. AGENTS_08 also calls this endpoint (see bidirectional dependency note above).
- Rules release API: `POST /rules/releases` creates a versioned release; `GET /rules/releases/current` returns active set with version label (PRD: "rules engine v1.4").

**Out**
- Specialist judgment heuristics that belong to AGENTS_06 agents (rules are data-driven conditions, not free-form LLM judgment).
- **Future: Unsloth fine-tuning data export (month 18+, design now)**
  - Design the training data export format in `docs/training_data_export.md` so AGENTS_08's audit trail becomes usable later.
  - `POST /rules/export-training?deal_id=...` → exports a structured JSONL of adjustment decisions (input: graph slice + rule context; output: target adjustment/flag + rationale) suitable for Unsloth supervised fine-tuning. Gated by `TRAINING_EXPORT_ENABLED=false` until month 18.
- **Not yet: LLM fine-tuning execution** — out of scope for the initial build.

## Dependencies

- `AGENTS_02/03` graph read.
- `AGENTS_00` LLM router for any LLM-assisted rule candidate triage (optional).
- `AGENTS_08` feedback pipeline — **bidirectional via event bus**: AGENTS_04 exposes `/rules/feedback` HTTP endpoint; AGENTS_08 publishes `feedback.received` events to Redis stream that AGENTS_04 subscribes to. No direct HTTP from AGENTS_08 → AGENTS_04.

## Contracts you publish

- `Adjustment {ulid, deal_id, line_item_ulid, rule_id, rule_version, delta_amount, rationale, confidence, ifrs_ref, source_refs[]}`.
- `Flag {ulid, deal_id, target_ulid, rule_id, rule_version, category, materiality, confidence, recommended_verification, source_refs[]}`.
- `GET /rules/releases/current` → `{version, rules[]}`.
- `POST /rules/feedback` request/response schema.

## Implementation notes

- Pure-Python evaluation is fine for v1; keep rule functions pure and deterministic given graph state.
- Every rule evaluation is logged to the audit trail (AGENTS_08) with input entity ULIDs and output refs.
- Confidence is computed from rule-defined weights + data quality (source recency, extractor confidence).
- Never mutate financials directly; only propose adjustments for AGENTS_06 to aggregate.

## Success criteria

- **`docs/rules_dsl_decision.md` delivered and reviewed** (M4 gate — blocks all other AGENTS_04 work).
- `GET /rules/releases/current` returns a non-empty, versioned ruleset.
- A seeded CFI rule (e.g. one-off expense add-back) fires on a fixture producing an `Adjustment` with rationale + IFRS ref + confidence.
- A flag rule (e.g. related-party revenue concentration) fires producing a `Flag` with materiality + recommended verification.
- Feedback `rejected` on a rule creates a new pending rule version without altering the active release.
- Re-running the same ruleset on the same graph is deterministic (same outputs).

## Tests

- `tests/rules/test_engine.py`: fixture graph → expected adjustments/flags.
- `tests/rules/test_determinism.py`: two runs → byte-identical outputs.
- `tests/rules/test_feedback.py`: rejected feedback → new version, active release unchanged.
- `tests/rules/test_release.py`: create release, switch active, rollback.
- `tests/rules/test_cfi_seed.py`: ≥15 CFI rules load and validate against the Rule schema.
- `tests/rules/test_sec_ingest.py`: a sample SEC letter → ≥1 candidate rule with provenance.
- `tests/rules/test_training_schema.py`: audit event fixture → converts to a fine-tuning training example per `docs/training_data_export.md` spec shape (input: graph slice + rule context; output: adjustment decision + rationale).

## Definition of done

`docs/rules_dsl_decision.md` delivered and reviewed (M4 gate passed), ≥15 CFI rules active, engine fires deterministically on fixtures, feedback endpoint writes versioned entries, and AGENTS_06 can consume `Adjustment[]`+`Flag[]`.

**EU AI Act evidence artifacts (for AGENTS_11 compliance pack):**
- `docs/rules_engine_versioning.md`: documents versioning scheme, release process, and audit trail integration.
- Every rule evaluation logged with `rule_id`, `rule_version`, `confidence`, `input_refs`, `output_refs` (consumable by AGENTS_08 audit trail).
