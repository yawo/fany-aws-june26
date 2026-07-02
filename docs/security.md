# Fany — Security & Secrets Management

## v1 (development)

- `.env` file at repo root, never committed. `infra/.env.example` documents every
  var consumed by any service or shared package.
- All secrets flow through env vars; no hardcoded values anywhere in the repo.
- MinIO local encryption keys: `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD`.
- Client-side document encryption before blob upload uses
  `DOCUMENT_ENCRYPTION_KEY`.
- `fany_config.SecretProvider` protocol is the cloud-agnostic abstraction;
  `EnvSecretProvider` is the dev fallback.

## Production (documented, not implemented in v1)

Use AWS Secrets Manager, HashiCorp Vault, or an equivalent KMS. Implement a
`SecretProvider` that reads from the chosen backend; shared packages contain
no AWS-specific SDKs, so cloud migrations are configuration-only.

### Secret rotation procedures

| Key | Rotation impact | Procedure |
|-----|-----------------|-----------|
| `LLM_*_API_KEY` | Low — just update env | Rotate on provider dashboard, update env, restart services. No data migration. |
| `DOCUMENT_ENCRYPTION_KEY` | High — requires re-encrypt | Generate new key; decrypt old blobs with old key; re-encrypt with new key; atomic switch (dual-write window recommended). Document the cutover timestamp in the audit trail. |
| `MINIO_ROOT_*` | Medium — storage access | Rotate via MinIO console; update env; restart services. Audit existing buckets for unexpected access. |
| `POSTGRES_*` | Medium — DB access | Rotate via DB admin (`ALTER ROLE`); update env; restart services that hold a connection pool. |
| `OTEL_*` / observability tokens | Low | Update env, restart. |

### Key per-client isolation (future)

v1 uses a single encryption key across all tenants. Production should move to
per-client data-encryption keys (DEKs) wrapped by a master key (KMS), so that
key rotation for one client never requires touching another client's blobs.
The `SecretProvider` protocol is the extension point.

### Minimum rotation cadence recommendations

- `LLM_*_API_KEY`: every 90 days, or immediately on personnel turnover.
- `DOCUMENT_ENCRYPTION_KEY`: every 12 months, or on suspected compromise.
- `MINIO_ROOT_*`: every 90 days.
- `POSTGRES_*`: every 90 days.

## Inter-service trust model (v1)

All services share the Docker Compose `fany.internal` bridge network. There is
no per-request auth or mTLS between services at this stage. When migrating to
cloud, add network policies / mTLS without changing business logic.

**Production network boundary (FULL_REVIEW_1 I2).** The dev compose
(`infra/docker-compose.yml`) publishes host ports on the data stores + every
internal service for local development convenience. The production override
(`infra/docker-compose.prod.yml`) drops those host port bindings so only the
`portal` BFF is reachable from outside `fany.internal`: the portal is attached
to both `fany.internal` + a `fany.edge` network and is the sole browser
ingress. A misconfigured ingress that exposes `fany.internal` to the office
network cannot reach `POST /rules/feedback` or `POST /audit/events` without
crossing the BFF (which carries the authenticated principal's scoping
headers). Run production with:

```
docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml up -d
```

For v2, add service-to-service mTLS or a shared JWT (the auth service already
issues JWTs; reuse the `decode_access_token` seam) and drop the network
boundary as the sole control.

## Multi-tenant isolation (v1)

Tenant isolation in v1 is enforced at the **application layer**, not by Postgres
row-level security (RLS). Every tenant-scoped table carries `organization_id`,
and every query the services run is scoped by it; the BFF derives the
`org_id` + `role` server-side from the verified AGENTS_15 login (never from a
browser-supplied field — see `docs/portal_auth.md`) and forwards them as
`X-User-Org` / `X-User-Role` so each upstream enforces scoping. The portal's
`/bff/agents/runs` is filtered by the principal's deal allow-list so a deal-
scoped principal never sees another tenant's runs.

**Signed-off deviation (P2-3 / PLAN_ADDITION_1 §8.4):** database RLS policies
are *not* implemented in v1. App-level scoping is the sole control. This is
acceptable for v1 because (a) no service exposes raw SQL to a tenant, (b) the
only browser ingress is the BFF, which authenticates and scopes every call, and
(c) inter-service calls stay on `fany.internal`. The production upgrade is to
add `CREATE POLICY ... USING (organization_id = current_setting('fany.org_id'))`
on each tenant table and set the GUC per connection from the forwarded org id —
defence in depth behind the app-level checks. Track under EU AI Act Art. 15.

## Audit retention (EU AI Act Art. 12 record-keeping)

Audit trails (AGENTS_08) are retained for **7 years** (`AUDIT_RETENTION_YEARS`,
default `7`; PLAN_ADDITION_1 §8.3). The audit store is **append-only** — there
is no early-delete API path in the service — and every signed export stamps
`retention_years` in its envelope so a downstream auditor can see the
obligation. Any ops/DB cleanup tooling MUST honour this horizon: rows younger
than `AUDIT_RETENTION_YEARS` must never be purged. See
`docs/compliance/eu_ai_act.md`.

## Anonymisation

Microsoft Presidio runs at ingestion (AGENTS_01) and before any external LLM
call (AGENTS_08). In dev and unit tests, `PRESIDIO_ENABLED=false` routes calls
to the mock fixture in `packages/fany-config/presidio_fixture.py`, which has
the same response contract as the real service.

## TODO: EU AI Act compliance tracking

- **Inter-service auth**: Deferred in v1 per the network-trust model above (all
  services share `fany.internal` bridge with no per-request auth). Network
  segregation via `fany.internal` / `fany.edge` is the sole control; see
  `infra/docker-compose.yml` lines 927-941. For EU AI Act compliance, track
  addition of service-to-service mTLS or JWT auth (reusing
  `decode_access_token`) in v2+.
