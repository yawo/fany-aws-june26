"""Admin auth + RBAC (AGENTS_14 §3).

AGENTS_15 (the full Auth & RBAC service) is not yet built, so the admin
service ships a minimal, honest RBAC seam that reuses the portal BFF's signed
bearer token (AGENTS_10) and stamps the principal + role on the request via
``X-User-Id`` / ``X-User-Role`` headers. The portal BFF resolves the bearer
token to a principal, looks up the user's role from the admin store, and
forwards both as server-side headers (the admin service is never exposed to
the browser; mirrors the AGENTS_12/13 scoping pattern).

When AGENTS_15 lands, this seam is replaced by a JWT verify against the IdP
JWKS + a role claim; the route handlers do not change (they depend on
``AdminPrincipal``, not on the verification mechanism).
"""

from fany_admin.auth.principal import AdminPrincipal, require_admin

__all__ = [
    "AdminPrincipal",
    "require_admin",
]
