# Rules Engine DSL Decision (M4 gate — AGENTS_04)

> Status: **Decision recorded — Python DSL with declarative YAML manifests.**
> Blocks: all other AGENTS_04 implementation work (per AGENTS_04 Scope §DSL analysis).
> Owner: AGENTS_04 (Rules Engine). Reviewers: AGENTS_06 (consumer), AGENTS_08 (audit), AGENTS_11 (EU AI Act).

## 1. Question

AGENTS_04 PRD phrasing: *"If required build a DSL with OCaml or equivalent, but analyze."*
The M4 gate forces an explicit comparison before any rule is written. This document is that
comparison and the decision it justifies.

The rules engine must:
1. Ingest graph entities (AGENTS_02/03) and fire adjustment/flag rules.
2. Be **versioned + immutable** (new versions are new rows; `active` set per release).
3. Be **auditable** to EU AI Act depth: every firing records `rule_id`, `rule_version`,
   `confidence`, `input_refs`, `output_refs`, cited standard (IFRS / CFI / SEC / ESMA).
4. Be **deterministic**: re-running the same ruleset on the same graph is byte-identical.
5. Be **iterable**: practitioners add/tune rules via the feedback loop (AGENTS_08); a
   rule release is a deployable artifact with a version label (PRD: "rules engine v1.4").
6. Export training data for a future Unsloth SFT run (design now, run month 18+).

## 2. Options compared

### Option A — Python DSL with declarative YAML manifests (recommended)

Rule authoring = one YAML manifest per rule under `data/rules/cfi/*.yml`:

```yaml
id: cfi.expense.add_back.one_off
version: "1.0.0"
name: One-off expense add-back
ifrs_ref: IAS 1.99
cfi_ref: CFI-EBITDA-1.2
condition:
  op: and
  args:
    - { op: line_item.matches_canonical, canonical: [OperatingExpense] }
    - { op: line_item.extra.tag, key: one_off, equals: true }
action:
  type: adjustment
  target_line_item: self
  delta: { op: negate, value: { op: line_item.value } }
  impact_estimate: { op: delta_amount }
  confidence_weight: 0.9
rationale: "Non-recurring operating expense; add back to normalised EBITDA (IAS 1.99)."
source: cfi-base
```

The `condition`/`action` blocks are a small, frozen operator vocabulary
(`and|or|not|line_item.*|aggregate.*|constant|compare.*|negate|...`) evaluated by a
pure-Python interpreter in `services/rules/src/fany_rules/evaluator.py`. The interpreter
takes `(rule_condition, graph_slice, context)` and returns a value + the list of node
ULIDs it touched (so every evaluation is audit-loggable without the rule author doing
anything). Rule *functions* remain pure and deterministic given graph state
(AGENTS_04 implementation note).

### Option B — OCaml DSL + interpreter

A separate OCaml program defining an algebraic data type for rule conditions/actions,
a parser, a type checker, and an evaluator emitting JSON consumable by the Python
service over stdin/FFI. Rule manifests could be either OCaml source fragments or a
serialised AST.

## 3. Comparison axes

### 3.1 Auditability (EU AI Act explainability) — **A wins**

- A: The operator vocabulary is enumerable, each operator logs its inputs/outputs, and
  the YAML manifest *is* the cited rule of record (stored verbatim at the rule's
  version). A human auditor reads the YAML and sees exactly the condition that fired.
  No foreign runtime semantics; no compiled artifact to diff against the "source".
- B: OCaml ADTs give stronger static guarantees on rule shape, but the audit surface is
  *the compiled interpreter*, not the rule. An auditor must trust that the OCaml
  evaluator matches its source and that the serialised AST they are shown was produced
  by that compiler. That is an extra trust boundary the EU AI Act art. 13 transparency
  obligation does not reward.

### 3.2 Iteration speed (practitioner feedback loop) — **A wins decisively**

- A: A practitioner proposes a rule change → AGENTS_08 writes `rejected`/`modified`
  feedback → a new YAML version lands in `data/rules/cfi/`, the release API cuts a new
  version, done. No toolchain, no recompilation, no CI for a second language.
- B: Changing the rule vocabulary itself requires recompiling the OCaml toolchain and
  shipping a new interpreter binary alongside the rule pack. That multiplies the release
  latency of the one thing the PRD wants to be fast (practitioner feedback → new version).

### 3.3 Determinism — **tie, A sufficient**

- A: The Python evaluator is pure and seeded by graph state (dict iteration order
  preserved by sorted keys in the engine). Byte-identical determinism is testable and
  enforced (`tests/rules/test_determinism.py`).
- B: OCaml is single-threaded and deterministic by default. Marginally stronger
  guarantees, but A already meets the success criterion.

### 3.4 Performance — **A sufficient, B unnecessary**

- A rule pack of ~60–80 rules over a deal graph of ~10³ nodes is microseconds-scale in
  pure Python. The PRD does not list rules-engine latency as a constraint; the 24–72h
  deal turnaround budget dwarfs any realistic rule pack. Premature optimisation here
  violates the PRD "minimal, senior-engineer code only" mandate.

### 3.5 Cost / operational complexity — **A wins**

- B adds an OCaml toolchain to the build, a second language to the container images, a
  cross-language serialisation boundary, and a second runtime to monitor. AGENTS_00's
  language strategy is "V1 (M1–M9): All services in Python." Introducing OCaml in Wave 4
  contradicts that decision without the evidence the PRD demands.

### 3.6 Type safety on rule authoring — **B marginal win**

- B's ADT + exhaustive pattern matching catches malformed rules at compile time. A
  recovers most of this with a Pydantic `Rule` schema + a manifest validator that runs
  at load time (`tests/rules/test_cfi_seed.py` asserts all seeded rules validate). The
  residual risk (a rule that loads but is semantically wrong) is identical in both
  options and is exactly what the feedback loop exists to correct.

## 4. Decision

**Build the rules engine as a Python DSL with declarative YAML manifests (Option A).**

OCaml is **not** introduced. The PRD's "if required" clause is not triggered: Option A
meets every success criterion (auditability, determinism, feedback iteration, EU AI Act
explainability) without the operational cost of a second language and toolchain. This is
also consistent with AGENTS_00's v1 language strategy.

## 5. Consequences for the build

- Rule authoring surface = YAML manifests under `data/rules/cfi/` (and later
  `data/rules/sec/`, `data/rules/esma/`).
- Rule schema = `fany_rules.Rule` (Pydantic) in `services/rules/src/fany_rules/rule.py`.
- Condition/action vocabulary = frozen operator set in `fany_rules/operators.py`,
  evaluated by `fany_rules.evaluator.Evaluator`.
- Versioning = immutable rule rows keyed by `(rule_id, version)`; releases are an
  ordered set of active rule versions with a semver label. See
  `docs/rules_engine_versioning.md`.
- Every evaluation logs `rule_id`, `rule_version`, `confidence`, `input_refs`,
  `output_refs` to the AGENTS_08 audit bus (operator-level introspection makes this
  automatic, not author-burdened).
- Training-data export (`docs/training_data_export.md`) consumes the same evaluation
  audit events, so the DSL choice does not constrain the future SFT pipeline.

## 6. Reviewers

- AGENTS_06 (consumer of `Adjustment[]`/`Flag[]`): confirms the contracts match.
- AGENTS_08 (audit trail): confirms the operator-level input/output refs are
  consumable.
- AGENTS_11 (EU AI Act): confirms versioning + audit artifacts satisfy art. 9–13.

Gate status: **passed** — implementation may begin.
