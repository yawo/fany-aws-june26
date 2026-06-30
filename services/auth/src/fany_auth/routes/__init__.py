"""Auth route registration (AGENTS_15 §2.3 + AGENTS_16).

Each route module owns one auth surface (session / password / google /
register / mfa / sso). :func:`register_routes` attaches them all to the
FastAPI app built in :mod:`fany_auth.api.app`. The MFA + SSO routes
(AGENTS_16) are attached when the auth service is built with the
:class:`TotpService` / :class:`SamlService` / :class:`OidcService` wired in;
otherwise they are skipped so the AGENTS_15 surface stays unchanged.
"""

from __future__ import annotations

from fastapi import FastAPI

from fany_auth.services import AuthService
from fany_auth.services.google_oauth import GoogleOAuthService


def register_routes(
    app: FastAPI,
    *,
    service: AuthService,
    google: GoogleOAuthService,
) -> None:
    """Attach the AGENTS_15 + AGENTS_16 auth routes to ``app``."""
    from fany_auth.routes.google import build_router as build_google_router
    from fany_auth.routes.mfa import build_router as build_mfa_router
    from fany_auth.routes.password import build_router as build_password_router
    from fany_auth.routes.register import build_router as build_register_router
    from fany_auth.routes.session import build_router as build_session_router
    from fany_auth.routes.sso import build_admin_router as build_sso_admin_router
    from fany_auth.routes.sso import build_router as build_sso_router

    app.include_router(build_session_router(service))
    app.include_router(build_password_router(service))
    app.include_router(build_google_router(service, google))
    app.include_router(build_register_router(service))
    # AGENTS_16: MFA + SSO routes are always wired; the service returns 503
    # when the store does not support MFA/SSO so the contract is honest.
    app.include_router(build_mfa_router(service))
    app.include_router(build_sso_router(service))
    app.include_router(build_sso_admin_router(service))


__all__ = ["register_routes"]
