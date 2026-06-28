# Portal auth (AGENTS_10)

> PRD: "Auth (OIDC or email magic-link; pick the simpler for v1, justify in
> `docs/portal_auth.md`). Deal + client scoping enforced server-side."

## v1 choice: signed HMAC bearer tokens

v1 ships a stateless, signed bearer-token scheme. The BFF
(`services/portal`) issues a token at `POST /bff/auth/token` and verifies it
on every other `/bff/*` route. Tokens are HMAC-SHA256 over a compact,
base64url JSON payload (`sub`, `client`, `deals`, `iat`, `exp`) and live for
1 hour (`TOKEN_TTL_SECONDS`).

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
  `/bff/agents/run`, `/bff/feedback`, etc. An empty allow-list means "all
  deals for this client" (server-side scoping still applies via
  `X-Client-Id`).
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
