# Presidio Anonymisation Configuration (AGENTS_08 — EU AI Act evidence artifact)

> Companion to `AGENTS_08.md`. Documents the PII entity roster, the EU
> locale-awareness posture, the re-identification procedure, and the
> feature-flag that toggles between the in-process mock redactor and the real
> Presidio HTTP service.

## 1. Service

`POST /anonymise` (owned by AGENTS_08, contract in
`packages/fany-config/src/fany_config/anonymise.py`). Consumed by:

- **AGENTS_01** — on upload, to produce a redacted view of stored documents
  (`services/ingestion/src/fany_ingestion/presidio.py` POSTs to
  `{PRESIDIO_ENDPOINT}/anonymise` when `PRESIDIO_ENABLED=true`, failing
  closed on transport/parse errors rather than leaking PII).
- **AGENTS_03** — before external LLM calls where policy requires it
  (AGENTS_03 `test_presidio_before_llm.py`, gated by `REQUIRES_AGENTS_08=1`).

## 2. PII entity roster

Default-strict for the EU roster (GDPR). The roster lives in
`packages/fany-config/src/fany_config/presidio_fixture.py` (`DEFAULT_ENTITIES`)
and is shared by the mock redactor + the real Presidio backend so the contract
is identical regardless of which backend is live:

| Entity | Pattern (mock) | Notes |
| :-- | :-- | :-- |
| `PERSON` | `Mr/Mrs/Ms/Dr + Name` | Extended by Presidio's NLP recognizer in production. |
| `EMAIL_ADDRESS` | RFC-ish email | |
| `IBAN_CODE` | ISO 13616 IBAN | EU-critical (SEPA payments). |
| `CREDIT_CARD` | 13–16 digit runs | |
| `ORGANIZATION` | `Foo GmbH / AG / S.A. / Ltd / Inc` | EU entity forms. |
| `LOCATION` | `City, Country` | |
| `PHONE_NUMBER` | international dialling runs | |

Callers can narrow the roster via `AnonymiseRequest.entities` (e.g. redact
only `IBAN_CODE` for a payments workflow). The roster is configurable via env
in production (AGENTS_08 scope: "Configurable anonymiser roster via env").

## 3. EU locale awareness

`AnonymiseRequest.locale` carries an optional EU locale tag (e.g. `fr-FR`,
`de-DE`). The real Presidio backend uses it to select the locale-specific
NLP model + the locale-aware anonymizer (e.g. French address formats, German
`Herr/Frau` honorifics). The mock redactor is locale-agnostic (regex-only) but
echoes the locale back on the response so callers can assert the posture.

Default-strict posture: when `entities` is omitted, the **full** EU roster is
applied. This is the GDPR "data minimisation by default" position — better to
over-redact in dev than to leak PII to an external LLM.

## 4. Re-identification procedure

Re-identification (mapping redacted tokens back to originals) is restricted to
**authorised roles only** (AGENTS_08 scope). The procedure:

1. The caller sets `AnonymiseRequest.return_mapping=true` **and** presents an
   authorised-role credential (enforced at the API gateway in production; the
   v1 service trusts the caller's role header, documented here as the gate).
2. The response includes `mapping: { "<ENTITY-N>": "<original>" }` — numbered
   per entity type so a repeated PII value gets distinct tokens (the mapping
   round-trips even when the same email appears twice).
3. The mapping is **never** persisted by AGENTS_08. It is returned to the
   authorised caller only; the audit trail records *that* anonymisation
   happened (`document.anonymised` event with `findings` count + entity types),
   not the mapping itself.
4. Re-identification is itself auditable: the `document.anonymised` audit event
   records `actor`, `ts`, and the entity roster applied.

Round-trip invariant (tested in `tests/audit/test_anonymise.py`):
replacing every token in `anonymised` with its `mapping` value reproduces the
original text exactly.

## 5. Feature flag

| Env var | Default | Effect |
| :-- | :-- | :-- |
| `PRESIDIO_ENABLED` | `false` | When `false`, the in-process mock redactor is used and the response carries `skipped=true` (+ the `X-Presidio-Skipped` header on the ingestion proxy). When `true`, the service POSTs to `{PRESIDIO_ENDPOINT}/anonymise`. |
| `PRESIDIO_ENDPOINT` | `http://presidio:5000` | The real Presidio analyzer+anonymizer HTTP service (AGENTS_00 owns the image). |
| `PRESIDIO_PORT` | `5000` | Host port for the Presidio analyzer container (FULL_REVIEW_1 B1). |
| `PRESIDIO_ANONYMIZER_PORT` | `5001` | Host port for the Presidio anonymizer sidecar (FULL_REVIEW_1 B1). |

## 5.1. The Presidio container (FULL_REVIEW_1 B1)

The `presidio` + `presidio-anonymizer` services are defined in
`infra/docker-compose.yml`. The analyzer image
(`mcr.microsoft.com/presidio-analyzer:latest`) listens on `:5000` and proxies
the `/anonymise` contract; the anonymizer sidecar replaces detected entities
with tokens. Both carry a healthcheck so `make e2e-infra` waits for them.

To run the live Presidio variant: copy `.env.example` to `.env`, set
`PRESIDIO_ENABLED=true`, then `make up && REQUIRES_INFRA=1 REQUIRES_AGENTS_08=1
uv run pytest tests/e2e/test_presidio_integration.py::test_live_presidio_pipeline`.

The mock redactor is deterministic: the same input + entities always produce
the same anonymised text + mapping, so tests are stable and the EU AI Act
"explainable" posture holds even in dev (an auditor can reproduce the
redaction without the real service).

## 6. Backend selection

```python
from fany_audit.anonymise import build_service
from fany_config import get_settings

settings = get_settings()
service = build_service(
    presidio_enabled=settings.presidio_enabled,
    presidio_endpoint=settings.presidio_endpoint,
)
response = service.anonymise(AnonymiseRequest(text=..., return_mapping=True))
```

When `presidio_enabled=False` the service never touches the network; when
`true`, a failed HTTP call raises (the API returns 502) rather than silently
returning unredacted text — a failure must never leak PII.
