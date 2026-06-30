# Auth & RBAC (AGENTS_15)

> Implements M8.5: email/password, Google OAuth, JWT session management, and
> role-based access control. Replaces the AGENTS_10 v1 signed-HMAC BFF token
> with a JWT issued by `services/auth`, while keeping the BFF + admin service
> route handlers unchanged (they depend on a principal, not on the
> verification mechanism).

## v1 → v2 token path

| Surface | v1 (AGENTS_10) | v2 (AGENTS_15) |
| :-- | :-- | :-- |
| Token issuer | `services/portal` (HMAC over a compact JSON body) | `services/auth` (JWT, HS256 by default) |
| Browser auth | `POST /bff/auth/token` (user_id + client_id) | `POST /auth/login` (email + password) or `GET /auth/google/callback` |
| Token verify | `fany_portal.auth.verify_token` (HMAC) | `fany_auth.decode_access_token` (JWT) |
| Refresh | none (re-issue) | `POST /auth/refresh` (rotated single-use session) |
| RBAC | `Principal` deals allow-list + admin role lookup | JWT `permissions` claim + `require_permission`/`require_role`/`require_org_access` |

The portal BFF keeps its `/bff/auth/token` endpoint as a **dev shim** so the
existing SPA + hermetic portal tests keep working while the SPA login page is
migrated. The documented production path is `POST /auth/login` (the SPA's
`login()` helper swaps `POST /bff/auth/token` → `POST /auth/login`).

## JWT structure (§2.4)

**Access token** (15 min):
```json
{"sub","email","role","org_id","permissions","iat","exp","jti","type":"access"}
```

**Refresh token** (7 days, single-use):
```json
{"sub","sid","iat","exp","jti","type":"refresh"}
```

`HS256` is the default; `RS256` (RSA) is the documented production upgrade —
set `AUTH_JWT_ALGORITHM=RS256` + supply an RSA key via `AUTH_JWT_SECRET`
(PEM). The verify path (`decode_access_token`) is the single seam to change.

## RBAC (§2.5/§2.6)

The closed permission vocabulary lives in `fany_auth.models.user`:
`ANALYST_PERMISSIONS` / `ADMIN_PERMISSIONS` / `ROLE_PERMISSIONS`. The JWT
`permissions` claim is derived from the role at issue time, so RBAC is
enforced without a per-request DB lookup. The middleware dependencies
(`require_permission`, `require_role`, `require_org_access`) build on
`get_current_user` (the single JWT verify path).

## Google OAuth (§3)

`GET /auth/google` → 302 to Google consent → `GET /auth/google/callback`
exchanges the code + issues tokens. `POST /auth/google/mobile` exchanges a
Google id token. Issuer + audience are verified (§3.2); the JWKS verify is
the documented production upgrade (the dev path uses Google's `tokeninfo`
endpoint).

## Hermetic posture

`InMemoryAuthStore` + `InMemorySessionStore` ship by default so the service
boots + the success criteria are exercisable without a live postgres. The
seeded admin (`admin@fany.example`) + analyst (`analyst@fany.example`) share
ids with the AGENTS_14 admin store so the BFF, admin, and auth services
agree on the same principal ids in dev. Dev passwords are documented in
`infra/.env.example` and **must** be rotated in any non-dev deployment.
