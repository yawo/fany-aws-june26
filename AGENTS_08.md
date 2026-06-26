# AGENTS_08 — Audit Trail & Feedback Pipeline (Layers 2/3)

> Depends on: `AGENTS_00`, `AGENTS_03` (provenance), `AGENTS_04` (rules feedback endpoint), `AGENTS_05` (audit event bus).
> PRD decision: Build & own. "Its existence is what allows a firm to use Fany on a live deal without existential risk. Every number is defensible back to a source." Also EU AI Act posture (Presidio anonymisation, structured audit trail, confidence levels, versioned rules).

## Goal

A machine-readable, versioned JSON audit trail capturing every data point, source document,
extraction decision, rule applied, agent action, and model assumption — with timestamps and
version numbers. Plus the Presidio anonymisation service and the practitioner feedback loop
that writes back into AGENTS_04's rules engine. This is both a compliance asset and the
long-term data moat (PRD Session 3).

## Scope

**In**
- `services/audit/`:
  - Audit trail store (Postgres table `audit_events` + append-only object storage for full payloads).
  - Consumer of the audit event bus emitted by AGENTS_01/03/04/05/06/07.
  - `GET /audit/events?deal_id=...&since=...` paginated, with `event_type`, `actor`, `ts`, `input_ref`, `output_ref`, `rule_version`, `confidence`, `source_refs[]`.
  - `GET /audit/trace/{entity_ulid}` → full provenance chain back to source documents (the "every number is defensible" query).
  - `POST /audit/export?deal_id=...` → signed JSON download (PRD: audit trail is JSON, versioned).
- Presidio anonymisation service:
  - `POST /anonymise` accepts text/Docling JSON → redacts PII (emails, IBANs, names configurable) → returns redacted payload + a mapping (for re-identification by authorised roles only).
  - Configurable anonymiser roster via env; EU locale-aware.
  - Used by AGENTS_01 (on upload) and AGENTS_03 (before external LLM calls where required by policy).
- Feedback pipeline:
  - `POST /feedback` accepts analyst validation/rejection of an adjustment or flag → publishes `feedback.received` event to Redis stream (subscribed by AGENTS_04) and writes to audit trail.
  - `GET /feedback/pending` for review queue.
  - Feedback is itself auditable (who, when, reason).
- Versioning: every audit event carries `schema_version`, `rules_version`, `extractor_version`, `agent_version`. Trail is append-only.

**Out**
- Rule definitions (AGENTS_04) — this agent only writes feedback to AGENTS_04's endpoint.
- Specialist logic (AGENTS_06).

## Dependencies

- `AGENTS_00` (postgres, obs, LLM optional for PII entity detection fallback).
- `AGENTS_03/04/05/06/07` emit audit events to the bus (contract defined by AGENTS_05).
- `AGENTS_04` feedback endpoint — **bidirectional via event bus**: AGENTS_08's `/feedback` endpoint publishes `feedback.received` event to Redis stream; AGENTS_04 subscribes and calls its own `/rules/feedback` internally. No direct HTTP from AGENTS_08 → AGENTS_04.

## Contracts you publish

- `AuditEvent` schema (in `packages/fany-config`) — the canonical envelope every service emits.
- `POST /anonymise` request/response.
- `POST /feedback` request/response.
- `GET /audit/trace/{entity_ulid}` response (provenance chain).

## Implementation notes

- Append-only: never UPDATE/DELETE audit rows; corrections are new rows referencing the prior.
- Provenance trace must walk edges (entity → extraction decision → source doc → page/bbox) within SLA (≤2s for a single entity on the demo dataset).
- Presidio: use the official python library; keep PII patterns configurable; default strict for EU (GDPR).
- Feedback loop must be deliberate from day one (PRD): even if no analysts yet, the path exists and is tested.
- Audit trail JSON is the future training dataset (PRD moat 1) — schema must be stable and rich enough to be a fine-tuning source at month 18.

## Success criteria

- After a fixture deal run, every adjustment, flag, and model assumption has an audit event with `source_refs[]` resolvable to a document + page.
- `GET /audit/trace/{line_item_ulid}` returns the full chain from reported number → IFRS normalisation → rule fired → adjustment → agent rationale → source quote.
- `POST /anonymise` on a fixture with emails/IBANs returns redacted text with a re-identification mapping.
- `POST /feedback` (reject) propagates to AGENTS_04 and creates a pending rule version; the feedback itself is auditable.
- Audit export JSON validates against the published schema.
- Append-only enforced: a second write with the same `ulid` is rejected.

## Tests

- `tests/audit/test_event_schema.py`: every emitted event validates against `AuditEvent`.
- `tests/audit/test_trace.py`: line item → full provenance chain returns expected depth.
- `tests/audit/test_append_only.py`: duplicate `ulid` insert rejected.
- `tests/audit/test_export.py`: export JSON schema-valid + signed URL works.
- `tests/audit/test_anonymise.py`: PII redacted; mapping round-trips.
- `tests/audit/test_feedback.py`: reject → `feedback.received` event published to Redis stream; AGENTS_04 subscription processes it; audit row created.
- `tests/audit/test_versioning.py`: event carries all four version fields.
- `tests/audit/test_training_export.py`: audit trail for a fixture deal → `POST /rules/export-training` (via AGENTS_04 BFF) produces training examples with correct input/output shape per `docs/training_data_export.md`.

## Definition of done

Full provenance traceable per entity, Presidio anonymisation working, feedback loop wired to AGENTS_04, audit export schema-published, and the trail is append-only + versioned — satisfying the EU AI Act "auditable, explainable" posture (PRD Moat 4).

**EU AI Act evidence artifacts (for AGENTS_11 compliance pack):**
- `docs/audit/audit_trail_schema.md`: documents `AuditEvent` schema, versioning, and extension points.
- `docs/audit/presidio_config.md`: documents PII patterns, EU locale awareness, and re-identification procedure.
- `GET /audit/trace/{entity_ulid}` endpoint satisfies Art. 13 (transparency).
