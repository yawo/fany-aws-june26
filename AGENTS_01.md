# AGENTS_01 — Ingestion & Document Management (Layer 1)

> Depends on: `AGENTS_00`.
> PRD decision: License & integrate (Category 3). Docling for extraction/OCR; encrypted local storage; manual upload in year one.

## Goal

A `services/ingestion` service that accepts PDF/Excel/image uploads from a client or the
portal, runs Docling extraction, encrypts the original + extracted payload, stores both,
registers the document in a registry (postgres), and emits a normalised extraction payload
for downstream services (AGENTS_03 extraction, AGENTS_02 graph).

## Scope

**In**
- FastAPI service `services/ingestion` with:
  - `POST /documents` (multipart) → upload + classify type (annual_report, interim, management_letter, news, other) via a thin classifier. Year-one classifier may be rule-based + LLM fallback through `fany_llm`.
  - `GET /documents/{id}` → metadata + signed URL to decrypted blob.
  - `GET /documents/{id}/extraction` → Docling JSON payload.
  - `POST /documents/{id}/anonymise` → runs Presidio (the Presidio service itself is owned by AGENTS_08; this agent calls it).
  - **`POST /documents/{deal_id}/checklist`** → PE analyst or portal declares expected document types for a deal: `{types: ["annual_report","interim","management_letter","audit_opinion","covenant_compliance","other"]}`. Creates/updates `documents_checklist` rows per type.
  - **`PATCH /documents/{deal_id}/checklist/{type}`** → mark a document type as `requested`, `received`, or `not_applicable`.
  - **`GET /documents/{deal_id}/coverage`** → returns the data room coverage map consumed by AGENTS_09: analysed docs + missing docs + requested-but-not-received docs.
- Docling integration: convert PDF/Excel/images → structured JSON (text blocks, tables, page refs). Persist page-level provenance so AGENTS_03 can cite.
- Encrypted storage: AES-256 client-side before write; keys via env (KMS abstraction, local key file in dev). Use the `Storage` protocol from `fany-config`.
- Document registry table `documents(id, ulid, client_id, deal_id, filename, mime, kind, sha256, storage_key, encryption_key_id, status, created_at)`.
- **Deal table** (minimal for v1, extensible for M13 billing): `deals(id, ulid, client_id, status, created_at, completed_at)`. `status` enum: `pending`, `in_progress`, `completed`. `completed_at` set when pipeline finishes. Used for future billing integration.
- **Data room checklist** (`documents_checklist` table): for every deal, a predefined set of expected document types holding which documents have been received, which are missing, and which have been requested but not yet provided. Updated by both upload (auto-matching) and portal UI (analyst marks requested).
- Idempotency: same `sha256` within a deal returns existing doc id.
- Emit a domain event `document.ingested` to Redis stream for AGENTS_03.

**Out**
- Knowledge graph population (AGENTS_02/03).
- Presidio engine internals (AGENTS_08).
- Data-room connectors (year two, placeholder endpoints below).

**Year-two ready placeholders**
- `GET /data-room/providers` → 503 with `{providers: [], message: "Data-room connectors available in year two", retry_after: "2027-01-01"}`.
- `POST /data-room/connect` → 503 with similar payload.
- These endpoints exist to document the future API surface; they always return 503 in year one.

## Dependencies

- `AGENTS_00` for config, LLM router, Storage protocol, observability, postgres, MinIO, Redis.
- **Presidio strategy**: AGENTS_01 uses a feature-flagged Presidio client (`PRESIDIO_ENABLED=false` by default in dev). When disabled, anonymise endpoint returns the input unchanged with a warning header `X-Presidio-Skipped: true`. This breaks the forward dependency on AGENTS_08. When AGENTS_08 is ready, enable the flag to route calls to the real Presidio service.

## Contracts you publish

- `DocumentRef {ulid, deal_id, kind, storage_key, extraction_payload_url}` — what AGENTS_03 consumes.
- Event schema on Redis stream `fany.events`:
  `{event:"document.ingested", document_ulid, deal_id, kind, ts}`.

## Implementation notes

- Docling is python; keep this service pure-python.
- Large files: streaming upload, chunked Docling conversion; background task via `arq` (redis worker) — do not block the request.
- Classification confidence threshold: if <0.6, mark `kind=other` and log.
- Never log raw document text at INFO; redact at the obs layer.

## Success criteria

- `POST /documents` with a sample PDF returns 201 with a `document_ulid` and status `received`.
- The extraction job reaches `extracted` within 60s for a ~50-page PDF and stores Docling JSON.
- Re-uploading the same file returns the same `document_ulid` (idempotent).
- Original blob on disk (MinIO) is ciphertext; downloading via the signed URL decrypts correctly.
- Anonymise endpoint returns a redacted payload; PII patterns (emails, IBANs) removed on a fixture containing them.
- `document.ingested` event appears on Redis stream.
- Data room checklist auto-updates on upload: when a document is classified, the matching checklist entry is automatically marked `received`.
- `GET /documents/{deal_id}/coverage` accurately reflects analysed / missing / requested statuses for a deal with a checklist.

## Tests

- `tests/ingestion/test_upload.py`: upload fixture PDF → 201, registry row exists, status transitions to `extracted`.
- `tests/ingestion/test_idempotency.py`: same file twice → same ulid.
- `tests/ingestion/test_encryption.py`: raw MinIO object is not the plaintext; download matches original bytes.
- `tests/ingestion/test_extraction.py`: Docling JSON has expected `text_blocks` and `tables` for a fixture; page references present.
- `tests/ingestion/test_classify.py`: annual report fixture → `kind=annual_report`.
- `tests/ingestion/test_anonymise.py`: when `PRESIDIO_ENABLED=false`, endpoint returns input with `X-Presidio-Skipped: true` header using fixture from `packages/fany-config/presidio_fixture.py`. When `PRESIDIO_ENABLED=true` and `REQUIRES_AGENTS_08=1` (integration), real Presidio call redacts PII.
- `tests/ingestion/test_event.py`: event published to Redis stream.
- `tests/ingestion/test_dataroom_placeholders.py`: `GET /data-room/providers` returns 503 with expected message body.
- `tests/ingestion/test_checklist.py`: create checklist for deal → upload matching doc → checklist entry auto-flips to `received`; missing entry stays `missing`.
- `tests/ingestion/test_coverage.py`: `GET /documents/{deal_id}/coverage` returns correct analysed/missing/requested counts.
- `tests/ingestion/test_checklist_patch.py`: PATCH type to "requested" → coverage reflects it.

**Chaos/resilience tests**
- `tests/ingestion/test_chaos_resumability.py` (gated by `REQUIRES_CHAOS=1`): ingestion worker is killed mid-extraction (SIGTERM), then restarted. Asserts: extraction resumes from checkpoint via arq job state; no duplicate documents in registry; status eventually reaches `extracted`.

## Definition of done

All success criteria + tests green; `/healthz` and `/readyz` reflect postgres/MinIO/Redis readiness; `.env.example` updated with any new vars (e.g. `INGESTION_WORKER_CONCURRENCY`).
