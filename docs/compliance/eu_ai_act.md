# EU AI Act compliance evidence pack (AGENTS_11)

> Companion to `AGENTS_11.md`. Maps each EU AI Act high-risk-AI-system
> obligation (Art. 9–15) to the concrete Fany artifact that satisfies it, so
> a lawyer relying on the engineering evidence can audit the system without
> reading the source. This is the engineering evidence a lawyer would rely on;
> a formal legal opinion is explicitly out of scope (AGENTS_11 "Out").

## Scope

Fany is a rules-based adjusted-financials engine for European mid-market PE.
The adjusted financials, red flags, and models are **rule + specialist**
outputs, not free-form LLM outputs: the LLM is confined to a judgment step
whose verdict is parsed against a frozen `RELATION=...;CONF=...` contract
(`docs/agents/revenue.md`, `services/graph/src/fany_graph/linker/judgment.py`).
The audit trail, versioning, anonymisation, and human-in-the-loop feedback
pathway are the moat the PRD calls out as "EU AI Act posture (Moat 4)".

## Obligation → artifact map

Each row cites the agent that owns the artifact + the path a lawyer can open.

| Art. | Obligation (EU AI Act) | Satisfied by | Artifact (open it) |
| :-- | :-- | :-- | :-- |
| Art. 9 | Risk-management system | AGENTS_04 rules engine + AGENTS_08 audit trail | `docs/rules_engine_versioning.md`, `docs/audit/audit_trail_schema.md` |
| Art. 10 | Data + data governance | AGENTS_01 ingestion + AGENTS_02 IFRS normalisation | `data/ifrs/`, `services/graph/src/fany_graph/ifrs/` |
| Art. 11 | Technical documentation | this pack + per-agent docs | `docs/compliance/eu_ai_act.md`, `docs/agents/*.md` |
| Art. 12 | Record-keeping (automatic logs) | AGENTS_08 append-only audit trail | `services/audit/src/fany_audit/store/base.py`, `docs/audit/audit_trail_schema.md` |
| Art. 13 | Transparency + instructions for use | AGENTS_08 provenance trace + AGENTS_09 citations | `services/audit/src/fany_audit/trace/walker.py`, `docs/output/citations.md` |
| Art. 14 | Human oversight | AGENTS_08 feedback → AGENTS_04 rule staging | `services/audit/src/fany_audit/feedback/pipeline.py`, `docs/rules_engine_versioning.md` §3 |
| Art. 15 | Accuracy, robustness, cybersecurity | AGENTS_04 determinism + AGENTS_08 signed export | `docs/rules_engine_versioning.md`, `services/audit/src/fany_audit/export/service.py` |

## 1. Audit trail exists + is versioned (Art. 12)

- **Append-only store.** `fany_audit.store.AuditStore.append` rejects a second
  write with the same `ulid` (`DuplicateAuditEventError`). The in-memory backend
  enforces it in process; the postgres backend additionally enforces it via
  `PRIMARY KEY` (`infra/init/audit_schema.sql`). Verified by
  `tests/e2e/test_audit_completeness.py::test_audit_store_rejects_duplicate_ulid`.
- **Versioned envelope.** Every `fany_config.AuditEvent` carries
  `schema_version`, `rules_version`, `extractor_version`, `agent_version`
  (even when `None`) so a future reader can migrate old trails forward.
  Verified by
  `tests/e2e/test_audit_completeness.py::test_every_audit_event_carries_version_fields`.
- **Signed, deterministic export.** `POST /audit/export?deal_id=...` produces
  a detached SHA-256 HMAC signature over the canonical JSON body; re-exporting
  the same trail yields the same signature. Verified by
  `tests/e2e/test_wirecard_synthetic.py::test_audit_export_json_is_valid_and_signed` and
  `tests/e2e/test_audit_completeness.py::test_audit_export_round_trips_with_signature`.
- **7-year retention.** Audit records are retained for 7 years
  (`AUDIT_RETENTION_YEARS`, default `7`; PLAN_ADDITION_1 §8.3). The store has no
  early-delete path, and each export stamps `retention_years` in its envelope so
  the obligation travels with the evidence. Ops/DB cleanup tooling must not purge
  rows younger than the horizon (policy recorded in `docs/security.md`).

## 2. Confidence levels on every adjustment (Art. 9)

- Every `fany_rules.Adjustment` / `Flag` carries a `confidence` in `[0,1]`,
  computed by `fany_rules.confidence.compute_confidence` (rule weight ×
  data-quality signal). Every `fany_config.AdjustmentLine` / `FlagLine`
  inherits the field; the aggregate `AdjustedFinancials.confidence` is the
  weighted mean documented in `docs/confidence_model.md`.
- Verified by `tests/e2e/test_red_flags.py::test_each_prd_red_flag_category_is_self_describing`
  (each surfaced flag has `0 ≤ confidence ≤ 1`).

## 3. Versioned rules engine (Art. 9)

- A rule is the immutable pair `(rule_id, rule_version)`; a new version is a
  new row, never an in-place edit. Exactly one **release** is active at a
  time; activating a new one flips the prior to `superseded` without deleting
  it (rollback always available + auditable). See
  `docs/rules_engine_versioning.md`.
- The active release version is stamped on every audit row
  (`rules_version`) and on `AdjustedFinancials.rule_versions`. Verified by
  `tests/e2e/test_wirecard_synthetic.py::test_adjusted_financials_contract_is_valid`.

## 4. Presidio anonymisation in place (Art. 10 + GDPR)

- `POST /anonymise` (AGENTS_08) redacts a default-strict EU PII roster
  (PERSON, EMAIL_ADDRESS, IBAN_CODE, CREDIT_CARD, ORGANIZATION, LOCATION,
  PHONE_NUMBER). The mock redactor is used when `PRESIDIO_ENABLED=false`
  (dev + hermetic tests); the real Presidio HTTP sidecar is called when
  `PRESIDIO_ENABLED=true`. See `docs/audit/presidio_config.md`.
- Anonymisation is wired into the LLM-judgment path
  (`fany_graph.linker.judgment.anonymise_text`) so PII is redacted before any
  external LLM call when `REQUIRES_AGENTS_08=1`. Verified by
  `tests/e2e/test_presidio_integration.py`.

## 5. Explainability: every output number traceable to source (Art. 13)

- `GET /audit/trace/{entity_ulid}` walks the audit trail + graph edges from a
  queried number back to the source documents + page/bbox that produced it
  (`fany_audit.trace.ProvenanceWalker`). Every displayed number in the
  one-page + analysis pack PDFs carries a footnote ref to an audit entity
  ULID, resolvable via the trace endpoint (`docs/output/citations.md`).
- Verified by
  `tests/e2e/test_audit_completeness.py::test_provenance_trace_resolves_line_item_to_source`
  and `tests/e2e/test_audit_completeness.py::test_every_adjustment_has_traceable_source`.

## 6. Human-in-the-loop feedback pathway (Art. 14)

- `POST /feedback` (AGENTS_08) writes an auditable `FeedbackRecord`
  (who/when/reason/decision) and publishes `feedback.received` to the Redis
  stream `fany:feedback`. AGENTS_04 subscribes and stages a new pending rule
  version — **no direct HTTP from AGENTS_08 to AGENTS_04** (EXEC.md Wave 4
  bidirectional rule). See `docs/rules_engine_versioning.md` §3.
- The feedback decision vocabulary is closed (`confirmed | rejected |
  modified`); `modified` requires a `modified_payload` so the staged rule is
  concrete, not free-text. Verified by
  `tests/e2e/test_audit_completeness.py::test_audit_trail_has_run_started_and_finished`
  (the run is bracketed) and the AGENTS_04 feedback tests.

## 7. Accuracy + robustness (Art. 15)

- **Determinism.** The rules engine fires in `(rule_id, rule_version)` then
  node-ULID order with no wall-clock reads inside a rule; the same
  `(release, graph_slice)` produces byte-identical `Adjustment[]` + `Flag[]`.
  The signed audit export is deterministic (sorted rows). Verified by
  `tests/e2e/test_wirecard_synthetic.py::test_audit_export_json_is_valid_and_signed`
  (re-export yields the same signature).
- **Golden snapshot regression.** `tests/e2e/test_golden_snapshot.py` guards
  the one-page PDF text + the `AdjustedFinancials` payload against a committed
  golden baseline (ULIDs + timestamps normalised; documented LLM-nondeterminism
  tolerance).
- **Model invariants.** LBO sources == uses (balance invariant); DCF WACC
  components cite a versioned Damodaran snapshot. Verified by
  `tests/e2e/test_audit_completeness.py::test_model_results_balance_and_carry_sources`.

## Known gaps (follow-ups, not blockers)

- **AGENTS_03 disclosure enrichment (closed).** The cross-document linker now
  enriches line items itself: the `enrich_line_items` linker node
  (`services/graph/src/fany_graph/linker/enrichment.py`) attaches
  `extra.prior_value` (from the prior annual report), `extra.related_party_amount`
  (parsed from a related-party footnote via the QUALIFIES edge the linker
  already wrote), and `extra.one_off` (from a one-off / restructuring
  disclosure) so a production run surfaces the PRD red flags without a
  test-side helper. `tests/e2e/_enrichment.py` is retained as a no-op
  regression guard that asserts the linker already enriched the slice.
- **Presidio real-HTTP client (closed).** `services/ingestion/src/fany_ingestion/presidio.py`
  now POSTs to `{PRESIDIO_ENDPOINT}/anonymise` (the AGENTS_08
  `AnonymiseResponse` contract) when `PRESIDIO_ENABLED=true`, failing closed
  on transport/parse errors rather than raising `NotImplementedError`.
- **Cohere embeddings routing (closed).** The Cohere embedder now routes
  through `fany_llm.create_embeddings` (a new optional `embeddings` LLM
  category) so the call gets the same cost tracking + base URL/key config as
  every chat call; no direct `openai.OpenAI` instantiation lives outside
  `packages/fany-llm`.
- **Formal legal opinion.** Explicitly out of scope (AGENTS_11 "Out"). This
  pack is the engineering evidence a lawyer would rely on, not the opinion
  itself.

## One-command proof

```bash
docker compose up -d   # base infra (postgres, redis, minio, falkordb, presidio)
make e2e               # tests/e2e — the M9 gate
```

`make e2e` runs `tests/e2e/test_wirecard_synthetic.py` (the release gate) plus the
red-flag, audit-completeness, golden-snapshot, compliance-pack, and
presidio-integration suites. The hermetic variants run in CI without
`REQUIRES_INFRA=1`; the live-container variants are gated by `REQUIRES_INFRA=1`.
