"""Auth service settings (AGENTS_15 §4 + AGENTS_16 §3).

Env-driven; deliberately does not import ``fany_config.Settings`` (which
requires DB/MinIO creds the auth service does not own) so the auth service
stays focused on identity. The shared ``ULID`` + ``new_id`` helpers come from
``fany_config`` so ids stay canonical across the platform.

AGENTS_16 §3 adds the MFA + SSO encryption keys (AES-256-GCM envelope over
:mod:`fany_auth.services.crypto`) and the SSO issuer/metadata defaults.
"""

from __future__ import annotations

import os

#: Default dev encryption keys. Production overrides via env. The keys are
#: passphrases; the crypto envelope derives a 32-byte AES key from each via
#: PBKDF2-HMAC-SHA256 (per-purpose salt) so any 32+ char passphrase works.
DEFAULT_MFA_ENCRYPTION_KEY = "fany-mfa-dev-key-32-bytes-xxxxxxxx"
DEFAULT_SSO_ENCRYPTION_KEY = "fany-sso-dev-key-32-bytes-xxxxxxxx"


def _parse_csv(raw: str) -> frozenset[str]:
    return frozenset(part.strip().lower().lstrip("@") for part in raw.split(",") if part.strip())


class AuthSettings:
    """Env-driven auth service settings.

    Each field reads the environment at construction time; the constructor
    accepts overrides so tests can pin a value without touching ``os.environ``
    (e.g. point at a known JWT secret + mock Google client).
    """

    def __init__(
        self,
        *,
        jwt_secret: str | None = None,
        jwt_algorithm: str | None = None,
        access_token_expire_minutes: int | None = None,
        refresh_token_expire_days: int | None = None,
        google_client_id: str | None = None,
        google_client_secret: str | None = None,
        google_redirect_uri: str | None = None,
        database_url: str | None = None,
        mfa_encryption_key: str | None = None,
        sso_encryption_key: str | None = None,
        saml_sp_entity_id: str | None = None,
        oidc_redirect_uri: str | None = None,
        google_allowed_emails: str | None = None,
        google_allowed_domains: str | None = None,
        google_default_org_id: str | None = None,
    ) -> None:
        self.jwt_secret = (
            jwt_secret
            if jwt_secret is not None
            else (os.environ.get("AUTH_JWT_SECRET", "fany-auth-dev-secret-key-min-32-chars-xx"))
        )
        self.jwt_algorithm = (
            jwt_algorithm
            if jwt_algorithm is not None
            else (os.environ.get("AUTH_JWT_ALGORITHM", "HS256"))
        )
        self.access_token_expire_minutes = (
            access_token_expire_minutes
            if access_token_expire_minutes is not None
            else int(os.environ.get("AUTH_ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
        )
        self.refresh_token_expire_days = (
            refresh_token_expire_days
            if refresh_token_expire_days is not None
            else int(os.environ.get("AUTH_REFRESH_TOKEN_EXPIRE_DAYS", "7"))
        )

        self.google_client_id = (
            google_client_id
            if google_client_id is not None
            else (os.environ.get("GOOGLE_CLIENT_ID", ""))
        )
        self.google_client_secret = (
            google_client_secret
            if google_client_secret is not None
            else (os.environ.get("GOOGLE_CLIENT_SECRET", ""))
        )
        self.google_redirect_uri = (
            google_redirect_uri
            if google_redirect_uri is not None
            else os.environ.get("GOOGLE_REDIRECT_URI", "http://localhost:8089/auth/google/callback")
        )

        # Google login provisioning policy: a Google identity that matches
        # no existing user is only auto-provisioned when its email or its
        # domain is allowlisted here. Empty (default) = deny unknown
        # identities, mirroring AUTH_ALLOW_SELF_REGISTER=0 — enabling
        # Google login must not silently open self-registration.
        self.google_allowed_emails = _parse_csv(
            google_allowed_emails
            if google_allowed_emails is not None
            else os.environ.get("FANY_GOOGLE_ALLOWED_EMAILS", "")
        )
        self.google_allowed_domains = _parse_csv(
            google_allowed_domains
            if google_allowed_domains is not None
            else os.environ.get("FANY_GOOGLE_ALLOWED_DOMAINS", "")
        )
        # Allowlisted Google users join this org (default: seeded Fany org,
        # same client_id as admin/demo deals) so their dashboard is scoped
        # to real deals instead of an empty personal client_id.
        self.google_default_org_id = (
            google_default_org_id
            if google_default_org_id is not None
            else os.environ.get(
                "FANY_GOOGLE_DEFAULT_ORG_ID", "01HK153X000000000000000009"
            )
        )

        self.database_url = (
            database_url if database_url is not None else (os.environ.get("AUTH_DATABASE_URL", ""))
        )

        # S6: RS256 asymmetric JWT signing (optional upgrade from HS256).
        self.jwt_private_key_path: str = os.environ.get("AUTH_JWT_PRIVATE_KEY_PATH", "")
        self.jwt_public_key_path: str = os.environ.get("AUTH_JWT_PUBLIC_KEY_PATH", "")
        self.jwt_private_key: str | None = None
        self.jwt_public_key: str | None = None
        if self.jwt_private_key_path and self.jwt_public_key_path and self.jwt_algorithm == "RS256":
            try:
                with open(self.jwt_private_key_path) as f:
                    self.jwt_private_key = f.read()
                with open(self.jwt_public_key_path) as f:
                    self.jwt_public_key = f.read()
            except OSError:
                pass  # ponytail: fall back to HS256 if files missing

        # AGENTS_16 §3: MFA + SSO encryption keys (AES-256-GCM envelope).
        self.mfa_encryption_key = (
            mfa_encryption_key
            if mfa_encryption_key is not None
            else os.environ.get("MFA_ENCRYPTION_KEY", DEFAULT_MFA_ENCRYPTION_KEY)
        )
        self.sso_encryption_key = (
            sso_encryption_key
            if sso_encryption_key is not None
            else os.environ.get("SSO_ENCRYPTION_KEY", DEFAULT_SSO_ENCRYPTION_KEY)
        )
        self.saml_sp_entity_id = (
            saml_sp_entity_id
            if saml_sp_entity_id is not None
            else os.environ.get("SAML_SP_ENTITY_ID", "https://fany.example/sp")
        )
        self.oidc_redirect_uri = (
            oidc_redirect_uri
            if oidc_redirect_uri is not None
            else os.environ.get("OIDC_REDIRECT_URI", "http://localhost:8089/auth/sso/callback")
        )

    def validate_production(self) -> None:
        """Refuse to boot with default secrets when not in dev."""
        env = os.environ.get("FANY_ENV", "production")
        if env == "dev":
            return
        if self.jwt_secret == "fany-auth-dev-secret-key-min-32-chars-xx":
            raise RuntimeError("AUTH_JWT_SECRET must be set in production")
        if self.mfa_encryption_key == DEFAULT_MFA_ENCRYPTION_KEY:
            raise RuntimeError("MFA_ENCRYPTION_KEY must be set in production")
        if self.sso_encryption_key == DEFAULT_SSO_ENCRYPTION_KEY:
            raise RuntimeError("SSO_ENCRYPTION_KEY must be set in production")


__all__ = [
    "AuthSettings",
    "DEFAULT_MFA_ENCRYPTION_KEY",
    "DEFAULT_SSO_ENCRYPTION_KEY",
]
