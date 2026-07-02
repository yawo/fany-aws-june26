# Portal auth (AGENTS_10)

> PRD: "Auth (OIDC or email magic-link; pick the simpler for v1, justify in
> `docs/portal_auth.md`). Deal + client scoping enforced server-side."

## v1 choice: signed HMAC bearer tokens over a verified AGENTS_15 login

Real users authenticate at `POST /bff/auth/login` with **email + password**
(or the Google button → `GET /auth/google`). The BFF forwards the credentials
to the AGENTS_15 auth service (`/auth/login`), and mints its own short-lived
signed bearer token **from the auth service's authoritative response** — the
principal's `user_id`, `org_id`, and `role` come from the verified login, never
from a browser-supplied field. Tokens are HMAC-SHA256 over a compact, base64url
JSON payload (`sub`, `client`, `deals`, `org`, `role`, `iat`, `exp`) and live
for 1 hour (`TOKEN_TTL_SECONDS`). The BFF verifies the token on every other
`/bff/*` route.

`POST /bff/auth/token` (self-asserted `user_id`/`client_id`) still exists but is
**dev-only** — it returns `404` unless `FANY_ENV=dev`, so a browser can never
mint a principal it chose for itself in a real deployment (FABLE_REVIEW_1 P1-1).

### Rate limiting (P3-8)

`/bff/*` shares the BFF's 100 req/min per-IP limiter. Because real login is now
proxied to the auth service (`/auth/login`), the auth service's own tighter
per-route limiter (`fany_auth.middleware.rate_limit`) sits in the credential-
check path, so brute-force attempts hit that bucket rather than only the
general one.

### Why not OIDC / magic-link for v1

- **No identity provider is wired into the demo stack.** The PRD build sequence
  (EXEC.md Wave 8) lands the portal last; standing up an OIDC IdP (Keycloak /
 Auth0 / Workforce) before there is a user store would add an entire
  service + migration path for a single demo tenant.
- **Magic-link requires an email transport** (SMTP or a provider) plus a
  one-time-token store with sweep jobs. That is more moving parts than the
  MVP needs to prove the success criteria (upload → run → PDFs → simulator →
  feedback, all behind auth).
- **The signed-token scheme is a strict subset of the OIDC model.** The
  browser still sends `Authorization: Bearer <token>`, the BFF still
  authorises per-request, and deal scoping is still enforced server-side. The
  only thing that changes when OIDC lands is *who mints the token*.

### What v1 enforces

- **401 without a token.** Every `/bff/*` route (except
  `POST /bff/auth/token`) requires a valid bearer; missing / malformed /
  expired tokens return `401`.
- **403 cross-deal.** A token carries an explicit `deals` allow-list. A
  principal scoped to deal A gets `403` on deal B's `/bff/documents`,
  `/bff/agents/run`, `/bff/feedback`, etc., and `/bff/agents/runs` is filtered
  to the allow-list so a scoped principal never lists another tenant's runs
  (FABLE_REVIEW_1 P2-1). An empty allow-list means "all deals for this org"
  (server-side org scoping still applies via `X-Client-Id` / `X-User-Org`).
- **Org-scoped billing/teams/etc.** `_org_id_for` forwards the verified
  `org_id` (not the user id) so `/bff/billing/*`, `/bff/teams/*`, and
  `/bff/notifications/*` key to the organisation (P2-2).

### Residual: per-deal ACLs (follow-up)

The AGENTS_15 JWT carries identity + org + role but not a per-deal allow-list
(there is no org→deal registry service in v1). A real login therefore gets an
empty allow-list = "all deals in the org", and cross-*org* isolation is the
enforced boundary. Fine-grained per-deal ACLs (a principal restricted to a
subset of their org's deals) are the documented follow-up: source the allow-list
from the teams service's deal assignments and stamp it on the principal at login.
- **Server-side scoping.** The browser never sees an internal service URL or
  a service-to-service key. The BFF derives `X-Client-Id` / `X-Deal-Id`
  from the principal and forwards them to the internal services.

## Production upgrade path (OIDC)

1. Stand up an OIDC IdP (Keycloak in compose, or a hosted provider).
2. Replace `POST /bff/auth/token` with an authorization-code + PKCE exchange
   against the IdP's `/token` endpoint. The BFF keeps the same
   `verify_token` shape; it just swaps the HMAC verify for a JWT signature
   verify against the IdP's JWKS.
3. Map the IdP `client_id` claim to `Principal.client_id` and the IdP
   `deal_ids` claim (or a server-side authorization table) to
   `Principal.deal_ids`. Deal scoping stays in the BFF so a misconfigured
   IdP claim cannot widen access.
4. Rotate `FANY_PORTAL_AUTH_KEY` out of the BFF once the IdP issues tokens.

## Token format

```
<body_b64>.<sig_hex>
```

- `body_b64`: base64url (no padding) of a compact JSON object:
  `{"sub","client","deals","iat","exp"}`.
- `sig_hex`: `HMAC-SHA256(FANY_PORTAL_AUTH_KEY, body_b64)` as lowercase hex.

`FANY_PORTAL_AUTH_KEY` defaults to `fany-portal-dev-auth-key` and **must** be
overridden in any non-dev deployment.
