# Rules Engine Versioning (AGENTS_04 — EU AI Act evidence artifact)

> Companion to `docs/rules_dsl_decision.md`. Documents the versioning scheme, the
> release process, and the audit-trail integration that makes every rule firing
> defensible under EU AI Act art. 9–13.

## 1. Versioning scheme

### 1.1 Rule identity

A rule is identified by the pair `(rule_id, rule_version)`. Both are immutable once a
rule version exists:

- `rule_id` — stable, human-readable, dotted (`cfi.expense.add_back.one_off`).
- `rule_version` — semver string (`"1.0.0"`). A new version is a **new row**, never an
  in-place edit. The active rule version for a given `rule_id` is decided by the
  release, not by the rule row itself.

A rule row carries: `id`, `version`, `name`, `ifrs_ref`, `cfi_ref?`, `condition` (DSL),
`action` (`{type, target_line_item, delta?, impact_estimate?, confidence_weight}`),
`rationale`, `source`. This is the `fany_rules.Rule` Pydantic model in
`services/rules/src/fany_rules/rule.py`, validated on load.

### 1.2 Releases

A *release* is an ordered, named set of `(rule_id, rule_version)` pairs with a semver
label (PRD example: "rules engine v1.4"). Releases are append-only:

- `POST /rules/releases` creates a release from the currently-staged rule versions.
- `GET /rules/releases/current` returns the active release (`{version, rules[]}`).
- Exactly one release is `active` at a time. Activating a new release flips the
  previous one to `superseded` without deleting it.
- Rollback = re-activating a prior release. The prior release's rows are untouched,
  so rollback is always available and auditable.

### 1.3 Source-of-truth storage

- Seed rule packs live as YAML manifests under `data/rules/cfi/` (later `sec/`,
  `esma/`). The loader (`fany_rules.pack.load_pack`) parses + validates every manifest
  against the `Rule` schema and refuses to load an invalid rule (test:
  `tests/rules/test_cfi_seed.py`).
- Runtime rule rows live in a `RuleStore` (in-memory in tests; a postgres-backed store
  in production). Feedback-driven new versions are written to the store, not to the
  seed manifests, so the seed pack stays the auditable baseline.

## 2. Release process

1. A rule change enters the system through one of:
   - a new YAML manifest in a rule pack (baseline authoring), or
   - a `POST /rules/feedback` with `decision=modified|rejected` (practitioner loop,
     see §3), which stages a new `(rule_id, new_version)` row with `status=draft`.
2. A release is cut with `POST /rules/releases` from the currently staged versions.
3. The new release becomes `active`; the prior release becomes `superseded`.
4. `GET /rules/releases/current` now returns the new release.

No release ever mutates a rule row that already exists; every change is additive
(a new version row + a new release pointing at it).

## 3. Feedback loop (AGENTS_08 → AGENTS_04)

`POST /rules/feedback` accepts:

```json
{
  "rule_id": "cfi.expense.add_back.one_off",
  "rule_version": "1.0.0",
  "decision": "rejected",
  "reason": "Add-back mis-classified a recurring restructuring charge.",
  "analyst_id": "analyst-7",
  "deal_id": "01J0DEAL..."
}
```

Semantics:

- `confirmed` — records agreement; no new version.
- `rejected` — stages a new pending rule version (copy of the old one with a bumped
  patch number and `status=draft`) for human review. The active release is **not**
  altered.
- `modified` — stages a new pending version with the modification captured in the
  feedback record; same active-release invariant.

AGENTS_08 publishes `feedback.received` to a Redis stream; AGENTS_04 subscribes and
calls its own `/rules/feedback` endpoint internally. There is no direct HTTP call from
AGENTS_08 to AGENTS_04 (EXEC.md Wave 4 bidirectional note).

The feedback record itself is auditable: who, when, reason, decision. It is written to
the `rule_feedback` table and surfaced on the release timeline.

## 4. Audit-trail integration

Every rule evaluation emits an audit event with:

- `rule_id`, `rule_version` — which rule fired.
- `confidence` — computed from `rule.action.confidence_weight` × data-quality signal
  (extractor confidence + source recency; see `fany_rules.confidence`).
- `input_refs` — the graph entity ULIDs the rule read.
- `output_refs` — the `Adjustment`/`Flag` ULIDs the rule produced.
- `deal_id`, `run_id`, `ts`, `actor="fany-rules"`.

These events are produced by the evaluator (operator-level introspection records every
node the condition touched, so the audit row is automatic rather than author-burdened)
and published to the AGENTS_08 audit bus. AGENTS_08 persists them in the append-only
`audit_events` trail and they are queryable via `GET /audit/trace/{entity_ulid}` so any
adjusted number is defensible back to its rule version + the graph entities that fed it.

## 5. EU AI Act posture

- **Art. 9 (risk management)**: rule firings are explicit, versioned, and reversible
  (rollback). A mis-firing rule can be superseded by a new release without rewriting
  history.
- **Art. 12 (logging)**: every evaluation is logged with the four-tuple above.
- **Art. 13 (transparency)**: the YAML manifest *is* the rule of record; an auditor
  reads the same text the engine evaluated. No compiled artifact, no hidden judgment.
- **Art. 14 (human oversight)**: the feedback loop puts a human gate on every
  practitioner-driven rule change before it reaches an active release.

## 6. Determinism invariant

`tests/rules/test_determinism.py` asserts two runs of the same release over the same
graph produce byte-identical `Adjustment[]` + `Flag[]` output. The evaluator achieves
this by: (a) sorting rule firings by `(rule_id, rule_version)`, (b) iterating graph
slices in ULID order, (c) never reading wall-clock or non-deterministic env inside a
rule.
