# Audit Trail Schema (AGENTS_08 — EU AI Act evidence artifact)

> Companion to `AGENTS_08.md`. Documents the canonical `AuditEvent` envelope,
> the versioning scheme, append-only enforcement, and the extension points so a
> downstream auditor (or lawyer relying on EU AI Act Art. 12 record-keeping)
> can read the trail without reading the source.

## 1. Canonical envelope

Every state-changing action across Fany emits exactly one
`fany_config.AuditEvent` row. The envelope is owned by AGENTS_08 and published
in `packages/fany-config/src/fany_config/audit_event.py` so every producer
(AGENTS_01/03/04/05/06/07) imports it without depending on the audit service.

| Field | Type | Required | Description |
| :-- | :-- | :-- | :-- |
| `ulid` | `ULID` | yes (auto) | Globally unique event id. Primary key of the append-only store. |
| `ts` | `str` (ISO-8601 UTC) | yes | When the action happened. |
| `event` | `AuditEventType` | yes | Closed-vocabulary event kind (see §3). |
| `actor` | `str` | yes | Service or user that produced the action (`fany-rules`, `analyst-7`, ...). |
| `deal_id` | `str?` | no | Deal ULID the event pertains to. |
| `schema_version` | `str` | yes (default `1.0.0`) | `AuditEvent` envelope schema version. |
| `rules_version` | `str?` | no | Active rules release version when the event fired. |
| `extractor_version` | `str?` | no | Extractor version that produced the cited entity. |
| `agent_version` | `str?` | no | Agent harness / specialist version that produced the action. |
| `input_ref` | `str?` | no | ULID of the entity read. |
| `output_ref` | `str?` | no | ULID of the entity produced. |
| `source_refs` | `list[str]` | no | Graph entity + document ULIDs the event depends on. |
| `confidence` | `float?` | no | Confidence in the action `[0,1]` (EU AI Act: confidence levels on every adjustment). |
| `extra` | `dict` | no | Producer-specific structured payload (`rule_id`, `run_id`, `page`, ...). |

The four version fields (`schema_version`, `rules_version`,
`extractor_version`, `agent_version`) are the AGENTS_08 "Versioning" note:
*every* audit event carries all four, even when `None`, so a future reader can
migrate old trails forward and defend every number back to the exact code +
rules version that produced it.

## 2. Versioning scheme

### 2.1 `schema_version` (envelope)

- Current: `1.0.0` (`fany_config.AUDIT_SCHEMA_VERSION`).
- Bumped only on a **breaking** structural change to the row.
- Additive fields do **not** bump it: the envelope is forward-compatible via
  `extra` (producers put unknown fields there; consumers query known fields
  then `extra`). This keeps the trail readable across releases without a
  migration per deploy.

### 2.2 Producer version fields

- `rules_version` — the active rules release label (AGENTS_04 `Release.version`,
  e.g. `1.4.0`).
- `extractor_version` — the extraction pipeline version (AGENTS_03
  `EXTRACTOR_VERSION`, e.g. `fany-extract-0.2`).
- `agent_version` — the agent harness / specialist version (AGENTS_05/06).

These are stamped by each producer at emit time; AGENTS_08 persists whatever it
receives as long as the envelope validates.

## 3. Event vocabulary

`AuditEventType` is a closed `StrEnum` (additive: new members appended, never
renamed/removed). Producers own a subset:

| Producer | Kinds |
| :-- | :-- |
| AGENTS_01 | `document.ingested`, `document.classified`, `document.anonymised` |
| AGENTS_03 | `entity.extracted`, `edge.written`, `ifrs.normalised` |
| AGENTS_04 | `rule.fired`, `rule.release.activated`, `feedback.received` |
| AGENTS_05/06 | `run.started`, `run.finished`, `run.interrupted`, `agent.dispatched`, `agent.completed` |
| AGENTS_07 | `model.assumption`, `model.run` |
| AGENTS_08 | `audit.exported`, `feedback.recorded` |

## 4. Append-only enforcement

The trail is append-only (AGENTS_08 success criterion + EU AI Act Art. 12
record-keeping). Enforcement is layered:

1. **Store layer** — `fany_audit.store.AuditStore.append` rejects a second write
   with the same `ulid` (`DuplicateAuditEventError`). The in-memory backend
   enforces this in-process; the postgres backend enforces it via `PRIMARY KEY`
   on `audit_events.ulid`.
2. **SQL grant layer** — `infra/init/audit_schema.sql` documents that the
   production app role is granted `INSERT` + `SELECT` only on `audit_events`
   (no `UPDATE`/`DELETE`). Corrections are **new rows** that cite the prior via
   `extra.corrects`; the old row is preserved verbatim.
3. **Consumer idempotency** — `fany_audit.bus.AuditBusConsumer` tracks the
   consumer group + acks redeliveries so a restarted consumer does not
   re-append rows (which would trip the append-only guard).

## 5. Storage

- **Postgres** (production): `audit_events` + `audit_feedback` tables in
  `infra/init/audit_schema.sql`. Indexes on `(deal_id, ts)`, `event`, `actor`,
  `input_ref`, `output_ref`, and a GIN index on `source_refs` for the
  provenance trace. Full payloads are stored as JSONB in `payload`; the indexed
  columns are duplicates for query speed.
- **Append-only object storage**: the canonical row *is* the JSONB payload;
  large sidecar artifacts (rendered PDFs, Docling JSON) are referenced by ULID
  and stored in MinIO by their owning service. AGENTS_08 never stores blobs.
- **In-memory** (dev/tests): `InMemoryAuditStore` mirrors the postgres contract
  closely enough that the read APIs behave identically against either backend.

## 6. Extension points

- **New event kind** — append a member to `AuditEventType`; no migration.
- **New producer field** — put it in `extra`; no schema bump.
- **Breaking envelope change** — bump `AUDIT_SCHEMA_VERSION`, ship a migration
  that reads old rows forward, and document the cutover date here.

## 7. Query APIs

| Endpoint | Purpose |
| :-- | :-- |
| `GET /audit/events?deal_id=...&since=...&event_type=...&actor=...` | Paginated, filtered event list. |
| `GET /audit/trace/{entity_ulid}` | Full provenance chain back to source documents (Art. 13 transparency). |
| `POST /audit/export?deal_id=...` | Signed, versioned JSON download of the whole trail. |
| `POST /audit/events` | Direct ingest for HTTP producers (the Redis stream is the default path). |

## 8. Determinism

The export is reproducible: re-exporting the same trail produces the same
canonical bytes + signature (rows sorted by `(ts, ulid)`; the signature covers
the deterministic body and excludes `exported_at`). This mirrors AGENTS_04's
determinism invariant so an auditor can diff two exports byte-for-byte.
