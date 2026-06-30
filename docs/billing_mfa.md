# Billing & MFA (AGENTS_16)

> Implements M10: Stripe billing integration, subscription management, TOTP
> multi-factor authentication, and SSO (SAML/OIDC). Extends the AGENTS_15 auth
> service with MFA + SSO, and adds a standalone billing service
> (`services/billing`) that owns subscription state + invoice history.

## Services

| Service | Port | Owns | Hermetic default |
| :-- | :-- | :-- | :-- |
| `services/billing` | 8094 | `billing_accounts`, `billing_history`, `license_tiers` (mirror) | In-memory store + mock Stripe client |
| `services/auth` | 8093 | `users`, `sessions`, `password_resets`, `user_mfa`, `sso_configurations` | In-memory store + dev JWT secret |

Both services are hermetic by default (no live postgres / Stripe key required
to boot or run the unit tests), mirroring the AGENTS_08/13/14/15 posture.

## Billing service (`services/billing`)

### Endpoints

**Public (principal resolved from `X-User-Id`/`X-User-Role`/`X-User-Org` headers
stamped by the portal BFF — the same scoping seam as the admin service):**

- `GET  /billing/subscription` — tier, status, credit use.
- `POST /billing/checkout` — create a Stripe checkout session for a tier.
- `POST /billing/portal` — create a Stripe customer-portal session.
- `GET  /billing/history` — invoice history.

**Webhooks:**

- `POST /billing/webhooks/stripe` — verify signature, dispatch the event.
  - `invoice.paid` → allocate credits + record invoice.
  - `invoice.payment_failed` → flag account `past_due` + notify.
  - `customer.subscription.updated` → sync tier + status.
  - `customer.subscription.deleted` → downgrade to `starter` + mark `canceled`.
  - `checkout.session.completed` → create billing account + activate subscription.

**Admin (`X-User-Role: admin` required):**

- `GET  /admin/billing/accounts` — paginated billing accounts + revenue.
- `PUT  /admin/billing/tiers/{tier_name}` — update a tier config.
- `POST /admin/billing/refund` — issue a Stripe refund.

### Stripe client

Two implementations behind the `StripeClient` protocol:
- `MockStripeClient` — deterministic, in-process; selected when
  `STRIPE_SECRET_KEY` is unset or the dev sentinel (`sk_test_fany_dev_sentinel`).
- `LiveStripeClient` — production; thin wrapper over the `stripe` SDK.

Idempotency keys (§5) are derived from the org id + a stable suffix so a
duplicate checkout/subscription call is a no-op rather than a double charge.

### Credit allocation

`invoice.paid` allocates the tier's `included_deals` as deal credits. The
billing store keeps a hermetic credits mirror; the postgres backend fans the
allocation out to the admin service (`PUT /admin/organizations/{id}/credits`)
in production — `organizations.deal_credits_remaining` is the canonical value
the rest of the platform reads. The `credit.low` notification fires when the
remaining credits drop below 20% of the tier's included deals (§2.10).

## MFA (`services/auth`)

### Endpoints

- `POST /auth/mfa/enable` — generate TOTP secret + QR URL + 8 backup codes.
- `POST /auth/mfa/verify` — verify a TOTP code; enable MFA on first success.
- `POST /auth/mfa/disable` — disable MFA (password + TOTP/backup code).
- `POST /auth/mfa/backup-codes` — regenerate backup codes.
- `POST /auth/login/mfa` — complete login with the second factor.

`POST /auth/login` returns `{"mfa_required": true, "user_id": ...}` when the
account has MFA enabled, so the SPA prompts for the TOTP code and POSTs
`/auth/login/mfa`.

### Security (§5)

- **MFA secret**: AES-256-GCM envelope (`fany_auth.services.crypto`) before
  storage; PBKDF2-HMAC-SHA256 (100k iters) derives the 32-byte key from
  `MFA_ENCRYPTION_KEY`.
- **Backup codes**: bcrypt-hashed (cost 12) before storage; returned as
  plaintext exactly once; single-use (consumed on verify).
- **TOTP**: `pyotp` (RFC 6238), `valid_window=1` (±30s clock skew).

## SSO (`services/auth`)

### Endpoints

- `GET  /auth/sso/{org_slug}` — redirect to the IdP (SAML/OIDC).
- `GET  /auth/sso/{org_slug}/callback` — complete the flow + issue tokens.
- `POST /admin/sso` — create an SSO configuration (admin only).
- `PUT  /admin/sso/{id}` — update.
- `DELETE /admin/sso/{id}` — delete.

### SAML

`SamlService` resolves the org's SSO config, builds the IdP redirect URL, and
extracts the NameID + attributes from the SAML response. The full
XML-signature verify (`python3-saml`) is the documented production upgrade;
the hermetic path trusts the configured certificate's presence (the contract
— `get_login_url` / `process_response` — is stable).

### OIDC

`OidcService` is a thin OAuth2/OIDC client over `httpx`: authorize redirect,
token exchange, userinfo fetch. The discovery + JWKS verify is the documented
production upgrade; the hermetic path trusts the issuer's tokeninfo endpoint
(mirrors the AGENTS_15 Google OAuth hermetic posture).

### SSO config encryption

The SSO config blob (SAML certificate / OIDC client secret) is AES-256-GCM
encrypted before storage (`SSO_ENCRYPTION_KEY`); the plaintext is never
persisted. Attribute mapping (email/name/groups) is stored as JSONB.

## Environment variables

```
# Stripe (unset STRIPE_SECRET_KEY -> mock client)
STRIPE_SECRET_KEY=
STRIPE_PUBLISHABLE_KEY=
STRIPE_WEBHOOK_SECRET=whsec_fany_dev

# Encryption
BILLING_ENCRYPTION_KEY=32-byte-hex-or-passphrase
MFA_ENCRYPTION_KEY=32-byte-hex-or-passphrase
SSO_ENCRYPTION_KEY=32-byte-hex-or-passphrase

# SSO
SAML_SP_ENTITY_ID=https://fany.example/sp
OIDC_REDIRECT_URI=http://localhost:8089/auth/sso/callback
```

## Portal BFF

The portal BFF proxies billing flows through `/bff/billing/*` and
`/bff/admin/billing/*`, resolving the principal from the bearer token and
forwarding it as `X-User-Id`/`X-User-Role`/`X-User-Org` headers. MFA flows hit
`/auth/mfa/*` directly on the auth service (the IdP); the Vite dev proxy
mounts `/auth` so the SPA shares one origin in development.

## Tests

```
make test                 # tests/billing + tests/auth (hermetic)
make billing-smoke        # GET /billing/subscription against a running service
make typecheck            # mypy --strict on services/billing + services/auth
```
