"""FastAPI application for the auth service (AGENTS_15 §2.1).

Exposes the AGENTS_15 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    POST /auth/login                    Email + password -> tokens + user.
    POST /auth/logout                   Revoke the refresh session.
    POST /auth/refresh                  Exchange a refresh token for a fresh pair.
    GET  /auth/me                       Principal claims + permissions.
    POST /auth/forgot-password          Create a reset token (constant response).
    POST /auth/reset-password            Consume the token + set a new password.
    POST /auth/change-password          Auth-required: verify current, set new.
    GET  /auth/google                   Redirect to Google's consent screen.
    GET  /auth/google/callback           Exchange the code, issue tokens.
    POST /auth/google/mobile             Exchange a Google id token (mobile/web).
    POST /auth/register                  Self-registration (disabled by default).
    POST /auth/mfa/enable                Generate TOTP secret + QR + backup codes.
    POST /auth/mfa/verify                Verify a TOTP code; enable on first success.
    POST /auth/mfa/disable               Disable MFA (password + code).
    POST /auth/mfa/backup-codes          Regenerate backup codes.
    POST /auth/login/mfa                 Complete login with the second factor.
    GET  /auth/sso/{org_slug}            Redirect to the SSO IdP (SAML/OIDC).
    GET  /auth/sso/{org_slug}/callback   Complete SSO + issue tokens.
    POST /admin/sso                      Create an SSO configuration.
    PUT  /admin/sso/{id}                 Update an SSO configuration.
    DELETE /admin/sso/{id}              Delete an SSO configuration.

Hermetic by default: in-memory user + session stores when no live postgres is
configured (mirrors AGENTS_08/13/14). The service issues JWT access/refresh
tokens (HS256 by default; RS256 is the documented upgrade path) and is the
single source of truth for the principal claim set the portal BFF + admin
service verify against (AGENTS_10/14 replace their signed-token seam with
``decode_access_token``).
"""

from __future__ import annotations

import os
from typing import Any, cast

from fastapi import FastAPI

from fany_auth.middleware.auth_middleware import CurrentUser, get_current_user
from fany_auth.routes import register_routes
from fany_auth.services import (
    GoogleOAuthService,
    InMemorySessionStore,
    PasswordService,
    SessionService,
)
from fany_auth.services.auth_service import AuthService
from fany_auth.settings import AuthSettings
from fany_auth.storage import AuthStore, build_store


def _build_store() -> AuthStore:
    dsn = os.environ.get("AUTH_DATABASE_URL", "")
    return cast(AuthStore, build_store(dsn=dsn))


def _build_sessions(*, expire_days: int) -> SessionService:
    # In-memory by default (no live postgres in dev/CI). The postgres
    # session backend lands with the production wiring; the contract is
    # stable (SessionService is the seam).
    return SessionService(InMemorySessionStore(), refresh_token_expire_days=expire_days)


def _build_google(settings: AuthSettings) -> GoogleOAuthService:
    return GoogleOAuthService(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=settings.google_redirect_uri,
        state_secret=settings.jwt_secret,
    )


def create_app(
    *,
    settings: AuthSettings | None = None,
    store: AuthStore | None = None,
    sessions: SessionService | None = None,
    google: GoogleOAuthService | None = None,
    password_service: PasswordService | None = None,
    allow_self_register: bool | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("auth", ready_fn=lambda: True)
    app = base
    s = settings or AuthSettings()
    app.state.auth_settings = s
    app.state.store = store
    app.state.sessions = sessions
    app.state.google = google
    app.state.password_service = password_service
    app.state.allow_self_register = (
        allow_self_register
        if allow_self_register is not None
        else os.environ.get("AUTH_ALLOW_SELF_REGISTER", "0") == "1"
    )

    def _store() -> AuthStore:
        if app.state.store is not None:
            return cast(AuthStore, app.state.store)
        st = _build_store()
        app.state.store = st
        return st

    def _sessions() -> SessionService:
        if app.state.sessions is not None:
            return cast(SessionService, app.state.sessions)
        ss = _build_sessions(expire_days=s.refresh_token_expire_days)
        app.state.sessions = ss
        return ss

    def _google() -> GoogleOAuthService:
        if app.state.google is not None:
            return cast(GoogleOAuthService, app.state.google)
        g = _build_google(s)
        app.state.google = g
        return g

    def _passwords() -> PasswordService:
        if app.state.password_service is not None:
            return cast(PasswordService, app.state.password_service)
        ps = PasswordService()
        app.state.password_service = ps
        return ps

    # AGENTS_16 §2.7/§2.8: MFA + SSO services. Built eagerly so the MFA/SSO
    # routes are functional out of the box; the service returns 503 only when
    # the store does not implement the AGENTS_16 MFA/SSO surface.
    from fany_auth.services.oidc_service import OidcService
    from fany_auth.services.saml_service import SamlService
    from fany_auth.services.totp_service import TotpService

    totp = TotpService()
    # REVIEW_OPUS_OCT H2: SAML is a year-2 procurement request, deferred off
    # the deploy path; SAML orgs get a 503 until FANY_ENABLE_SAML=1.
    saml = (
        SamlService(sp_entity_id=s.saml_sp_entity_id)
        if os.environ.get("FANY_ENABLE_SAML") == "1"
        else None
    )
    oidc = OidcService()

    @app.on_event("startup")
    def _validate_secrets() -> None:
        s.validate_production()

    service = AuthService(
        store=_store(),
        sessions=_sessions(),
        settings=s,
        password_service=_passwords(),
        totp_service=totp,
        saml_service=saml,
        oidc_service=oidc,
    )

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "auth"}

    register_routes(app, service=service, google=_google())

    # Q6: mount versioned routes under /v1/auth/* (backwards compat: /auth/ stays)
    from fany_obs import API_VERSION

    from fany_auth.routes.mfa import build_router as _build_mfa_v1
    from fany_auth.routes.password import build_router as _build_password_v1
    from fany_auth.routes.session import build_router as _build_session_v1

    _session_router = _build_session_v1(service)
    _password_router = _build_password_v1(service)
    _mfa_router = _build_mfa_v1(service)
    app.include_router(_session_router, prefix=f"/{API_VERSION}")
    app.include_router(_password_router, prefix=f"/{API_VERSION}")
    app.include_router(_mfa_router, prefix=f"/{API_VERSION}")

    # Q6: deprecation header on unversioned /auth/ routes
    @app.middleware("http")
    async def auth_deprecation_middleware(request: Any, call_next: Any) -> Any:
        response = await call_next(request)
        path = request.url.path
        # ponytail: tag old /auth/ routes only (not /healthz, /readyz, /v1/*)
        if path.startswith("/auth/") and not path.startswith(f"/{API_VERSION}/"):
            response.headers["Deprecation"] = "true"
            response.headers["Sunset"] = "2027-06-30"
        return response

    # S7: CORS middleware
    from fastapi.middleware.cors import CORSMiddleware

    cors_origins_raw = os.environ.get("AUTH_CORS_ORIGINS", "")
    if cors_origins_raw:
        cors_origins = [o.strip() for o in cors_origins_raw.split(",") if o.strip()]
    else:
        # ponytail: sensible dev defaults
        cors_origins = ["http://localhost:3000", "http://localhost:5173"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("AUTH_PORT", "8093")))


__all__ = ["CurrentUser", "app", "create_app", "get_current_user"]
