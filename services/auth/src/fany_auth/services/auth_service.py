"""High-level auth orchestration (AGENTS_15 §3).

Ties together the user store, password service, JWT service, and session
service so the route layer is thin. The route handlers translate
``AuthError`` -> HTTP statuses; everything else is a service-layer concern.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from fany_auth.models.mfa import MfaSetup, MfaVerifyResponse, UserMfa
from fany_auth.models.session import TokenPair, UserPublic
from fany_auth.models.sso import SsoConfigPayload, SsoConfiguration
from fany_auth.models.user import User, UserCreate, UserUpdate
from fany_auth.services.backup_codes_service import hash_backup_code
from fany_auth.services.google_oauth import GoogleUserInfo

if TYPE_CHECKING:
    from fany_auth.services.oidc_service import OidcService
    from fany_auth.services.saml_service import SamlService
    from fany_auth.services.totp_service import TotpService
from fany_auth.services.jwt_service import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from fany_auth.services.password_service import PasswordService
from fany_auth.services.session_service import SessionService
from fany_auth.settings import AuthSettings
from fany_auth.storage import AuthStore

log = logging.getLogger("fany_auth.service")
_audit = logging.getLogger("fany_auth.audit")


def _audit_event(event: str, *, user_id: str = "", ip: str = "", **extra: Any) -> None:
    """Structured audit log + Redis stream publish for auth events (S9)."""
    import json

    payload = {"event": event, "user_id": user_id, "ip": ip, **extra}
    _audit.info(json.dumps(payload))
    # S9: publish to the shared audit Redis stream for persistence by AGENTS_08
    _publish_to_audit_stream(event, user_id=user_id, ip=ip, extra=extra)


def _publish_to_audit_stream(event: str, *, user_id: str, ip: str, extra: dict[str, Any]) -> None:
    """Best-effort publish to fany:audit Redis stream."""
    import json
    import os
    from datetime import UTC, datetime

    redis_url = os.environ.get("AUTH_REDIS_URL", "") or os.environ.get("REDIS_URL", "")
    if not redis_url:
        return
    try:
        from fany_config import AuditEvent, AuditEventType, new_id

        # Map auth event strings to canonical types (best-effort)
        type_map = {
            "login_success": AuditEventType.AUTH_LOGIN_SUCCESS,
            "login_failed": AuditEventType.AUTH_LOGIN_FAILED,
            "login_locked": AuditEventType.AUTH_LOGIN_LOCKED,
            "password_changed": AuditEventType.AUTH_PASSWORD_CHANGED,
            "password_reset": AuditEventType.AUTH_PASSWORD_RESET,
            "mfa_enabled": AuditEventType.AUTH_MFA_ENABLED,
            "mfa_disabled": AuditEventType.AUTH_MFA_DISABLED,
        }
        event_type = type_map.get(event)
        if event_type is None:
            return
        audit_event = AuditEvent(
            ulid=new_id(),
            ts=datetime.now(UTC).isoformat(),
            event=event_type,
            actor=user_id or "anonymous",
            extra={"ip": ip, **extra},
        )
        import redis

        r = redis.from_url(redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
        r.xadd("fany:audit", {"event": json.dumps(audit_event.model_dump(mode="json"))})
    except Exception:
        pass  # ponytail: best-effort, never block login on audit publish failure


class AuthError(Exception):
    """Base auth error (routes map these to 4xx)."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class MfaRequiredError(Exception):
    """Signal that login needs a second factor (AGENTS_16 §2.5).

    Raised by :meth:`AuthService.login` when the user has MFA enabled. The
    route layer catches it and returns ``{"mfa_required": true, ...}`` instead
    of a token pair.
    """

    def __init__(self, *, user_id: str) -> None:
        super().__init__("MFA required")
        self.user_id = user_id
        self.status = 200  # the login itself succeeded; a second step is needed


def _store_supports_mfa(store: AuthStore) -> bool:
    """Whether the store implements the AGENTS_16 MFA surface.

    Existing AGENTS_15 stores that did not add the MFA methods return False
    here so the auth service boots unchanged; the MFA routes 503 when the
    store does not support MFA.
    """
    return all(hasattr(store, attr) for attr in ("get_mfa", "upsert_mfa", "delete_mfa"))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _to_public(user: User) -> UserPublic:
    return UserPublic(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        organization_id=user.organization_id,
        organization_name=user.organization_name,
    )


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class AuthService:
    """Login / refresh / logout / OAuth / password flows (AGENTS_15 §3)."""

    def __init__(
        self,
        *,
        store: AuthStore,
        sessions: SessionService,
        settings: AuthSettings,
        password_service: PasswordService | None = None,
        totp_service: TotpService | None = None,
        saml_service: SamlService | None = None,
        oidc_service: OidcService | None = None,
    ) -> None:
        self._store = store
        self._sessions = sessions
        self._settings = settings
        self._passwords = password_service or PasswordService()
        # AGENTS_16 §2.2/§2.7/§2.8: MFA + SSO services are optional so the
        # AGENTS_15 login/refresh/logout flows stay backward-compatible when
        # the auth service is built without the MFA/SSO routes wired.
        self._mfa_store = store if _store_supports_mfa(store) else None
        self._totp = totp_service
        self._saml = saml_service
        self._oidc = oidc_service

    @property
    def store(self) -> AuthStore:
        return self._store

    @property
    def sessions(self) -> SessionService:
        return self._sessions

    @property
    def passwords(self) -> PasswordService:
        return self._passwords

    @property
    def settings(self) -> AuthSettings:
        return self._settings

    # ----------------------------------------------------------- login/logout

    def login(
        self,
        *,
        email: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenPair:
        from fany_auth.middleware.rate_limit import (
            clear_failed_logins,
            is_account_locked,
            record_failed_login,
        )

        if is_account_locked(email):
            _audit_event("login_locked", ip=ip_address or "", reason="account_locked")
            raise AuthError("account temporarily locked", status=423)
        user = self._store.get_user_by_email(email)
        if user is None or not user.password_hash:
            record_failed_login(email)
            _audit_event("login_failed", ip=ip_address or "", reason="unknown_user")
            raise AuthError("invalid credentials", status=401)
        if not self._passwords.verify(user.password_hash, password):
            record_failed_login(email)
            _audit_event(
                "login_failed", user_id=user.id, ip=ip_address or "", reason="bad_password"
            )
            raise AuthError("invalid credentials", status=401)
        if user.status == "inactive":
            raise AuthError("account is inactive", status=403)
        clear_failed_logins(email)
        # AGENTS_16 §2.5: if MFA is enabled, require the second factor. The
        # route returns ``mfa_required: true`` so the SPA prompts for the
        # TOTP code; the second step is ``POST /auth/login/mfa``.
        mfa = self._mfa_store.get_mfa(user.id) if self._mfa_store is not None else None
        if mfa is not None and mfa.mfa_enabled:
            raise MfaRequiredError(user_id=user.id)
        _audit_event("login_success", user_id=user.id, ip=ip_address or "")
        self._store.update_user(
            user.id,
            UserUpdate(last_login_at=datetime.now(UTC).isoformat()),
        )
        return self._issue_tokens(user, user_agent=user_agent, ip_address=ip_address)

    def login_with_mfa(
        self,
        *,
        email: str,
        password: str,
        mfa_code: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenPair:
        """``POST /auth/login/mfa`` (AGENTS_16 §2.5)."""
        from fany_auth.middleware.rate_limit import (
            clear_failed_logins,
            is_account_locked,
            record_failed_login,
        )

        if is_account_locked(email):
            raise AuthError("account temporarily locked", status=423)
        user = self._store.get_user_by_email(email)
        if user is None or not user.password_hash:
            record_failed_login(email)
            raise AuthError("invalid credentials", status=401)
        if not self._passwords.verify(user.password_hash, password):
            record_failed_login(email)
            raise AuthError("invalid credentials", status=401)
        if user.status == "inactive":
            raise AuthError("account is inactive", status=403)
        if self._mfa_store is None or self._totp is None:
            raise AuthError("MFA not available", status=400)
        mfa = self._mfa_store.get_mfa(user.id)
        if mfa is None or not mfa.mfa_enabled or not mfa.mfa_secret_encrypted:
            raise AuthError("MFA not enabled for this account", status=400)
        secret = self._decrypt_mfa_secret(mfa.mfa_secret_encrypted)
        if not self._totp.verify(secret=secret, code=mfa_code, user_id=user.id):
            # Backup-code fallback (AGENTS_16 §2.5: "Backup codes work as
            # fallback"). Consumes the code on success (single-use).
            if not self._mfa_store.consume_backup_code(user.id, mfa_code):
                record_failed_login(email)
                raise AuthError("invalid MFA code", status=401)
        clear_failed_logins(email)
        self._store.update_user(
            user.id,
            UserUpdate(last_login_at=datetime.now(UTC).isoformat()),
        )
        return self._issue_tokens(user, user_agent=user_agent, ip_address=ip_address)

    def refresh(self, refresh_token: str) -> TokenPair:
        try:
            payload = decode_refresh_token(refresh_token, self._settings)
        except TokenError as exc:
            raise AuthError(str(exc), status=401) from exc
        user_id = str(payload.get("sub", ""))
        session = self._sessions.validate(refresh_token)
        if session is None or session.user_id != user_id:
            raise AuthError("session revoked or invalid", status=401)
        user = self._store.get_user(user_id)
        if user is None or user.status == "inactive":
            raise AuthError("user not available", status=401)
        # Rotate the refresh session (single-use refresh tokens).
        self._sessions.revoke(refresh_token)
        return self._issue_tokens(user)

    def logout(self, *, access_user_id: str, refresh_token: str) -> None:
        """Revoke the refresh session (AGENTS_15 success criterion)."""
        try:
            payload = decode_refresh_token(refresh_token, self._settings)
        except TokenError:
            # A bad/expired refresh token on logout is a no-op (already gone).
            return
        if str(payload.get("sub", "")) != access_user_id:
            # The refresh token must belong to the authenticated principal.
            return
        self._sessions.revoke(refresh_token)

    # --------------------------------------------------------------- OAuth

    def _ensure_google_org(self, user: User) -> User:
        """Backfill org for Google users provisioned before default-org.

        Without an org the BFF scopes the principal to the user id, so the
        dashboard (filtered by client_id=org) renders empty even though
        deals exist under the seeded org.
        """
        org = self._settings.google_default_org_id
        if user.organization_id or not org:
            return user
        try:
            return self._store.update_user(
                user.id, UserUpdate(organization_id=org)
            )
        except Exception:  # noqa: BLE001 - login must not fail on backfill
            log.warning("google org backfill failed for %s", user.id)
            return user

    def find_or_create_user_from_google(self, info: GoogleUserInfo) -> tuple[User, bool]:
        """Find or create a user from a verified Google identity (§3.2)."""
        existing = self._store.get_user_by_provider(provider="google", provider_id=info.sub)
        if existing is not None:
            return self._ensure_google_org(existing), False
        # Fall back to email match: the existing user keeps their role/org.
        by_email = self._store.get_user_by_email(info.email)
        if by_email is not None:
            return self._ensure_google_org(by_email), False
        # Unknown identity: auto-provision only when allowlisted
        # (FANY_GOOGLE_ALLOWED_EMAILS / _DOMAINS). Default empty = deny,
        # so Google login never opens self-registration by accident.
        email = info.email.lower()
        domain = email.rpartition("@")[2]
        if (
            email not in self._settings.google_allowed_emails
            and domain not in self._settings.google_allowed_domains
        ):
            raise AuthError(
                "this Google account is not authorized for Fany; "
                "ask an administrator to invite you",
                status=403,
            )
        user = self._store.create_user(
            UserCreate(
                email=info.email,
                name=info.name,
                role="analyst",
                organization_id=self._settings.google_default_org_id or None,
                auth_provider="google",
                provider_id=info.sub,
                avatar_url=info.picture,
            )
        )
        return user, True

    def google_login(self, info: GoogleUserInfo) -> TokenPair:
        user, is_new = self.find_or_create_user_from_google(info)
        if user.status == "inactive":
            raise AuthError("account is inactive", status=403)
        pair = self._issue_tokens(user)
        return pair.model_copy(update={"is_new_user": is_new})

    # ----------------------------------------------------------- passwords

    def forgot_password(self, email: str) -> str:
        """Create a reset token; return the plaintext token (caller delivers it).

        Always returns a token-shaped string (even when the user does not exist)
        so the endpoint cannot be used to enumerate accounts (AGENTS_15 §2.3:
        ``{ reset_sent: bool }`` is constant regardless of existence).
        """
        user = self._store.get_user_by_email(email)
        if user is None:
            # Return a dummy token so the response shape is constant.
            return secrets.token_urlsafe(32)
        return self._create_password_reset(user.id)

    def _create_password_reset(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        token_hash = _hash_token(token)
        expires_at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        self._store.create_password_reset(
            user_id=user_id, token_hash=token_hash, expires_at=expires_at
        )
        return token

    def reset_password(self, token: str, new_password: str) -> None:
        user_id = self._store.consume_password_reset(_hash_token(token))
        if user_id is None:
            raise AuthError("invalid or expired reset token", status=400)
        # S3: validate password strength before hashing
        from fany_auth.services.password_service import validate_strength

        try:
            validate_strength(new_password)
        except ValueError as exc:
            raise AuthError(str(exc), status=422) from exc
        new_hash = self._passwords.hash(new_password)
        self._store.set_password_hash(user_id, new_hash)
        self._sessions.revoke_all_for_user(user_id)
        _audit_event("password_reset", user_id=user_id)

    def change_password(self, *, user_id: str, current_password: str, new_password: str) -> None:
        user = self._store.get_user(user_id)
        if user is None:
            raise AuthError("user not found", status=404)
        if not user.password_hash or not self._passwords.verify(
            user.password_hash, current_password
        ):
            raise AuthError("current password is incorrect", status=400)
        # S3: validate password strength before hashing
        from fany_auth.services.password_service import validate_strength

        try:
            validate_strength(new_password)
        except ValueError as exc:
            raise AuthError(str(exc), status=422) from exc
        self._store.set_password_hash(user_id, self._passwords.hash(new_password))
        self._sessions.revoke_all_for_user(user_id)
        _audit_event("password_changed", user_id=user_id)

    # ----------------------------------------------------------- MFA (AGENTS_16 §2.7)

    def enable_mfa(self, *, user_id: str, password: str | None = None) -> MfaSetup:
        """Generate a TOTP secret + QR URL + backup codes (AGENTS_16 §2.5).

        The secret is encrypted at rest (AES-256-GCM, §5) before the store
        persists it; the plaintext secret is returned exactly once so the
        authenticator app can enroll it. Backup codes are bcrypt-hashed before
        storage and returned as plaintext exactly once (§5).

        S8: requires password re-confirmation before enabling MFA.
        """
        if self._mfa_store is None or self._totp is None:
            raise AuthError("MFA not available on this store", status=503)
        user = self._store.get_user(user_id)
        if user is None:
            raise AuthError("user not found", status=404)
        # S8: verify password before proceeding
        if not password:
            raise AuthError("password is required to enable MFA", status=400)
        if not user.password_hash or not self._passwords.verify(user.password_hash, password):
            raise AuthError("invalid credentials", status=401)
        secret = self._totp.generate_secret()
        backup_codes = self._totp.generate_backup_codes()
        encrypted = self._encrypt_mfa_secret(secret)

        existing = self._mfa_store.get_mfa(user_id)
        created_at = existing.created_at if existing is not None else _now_iso()
        self._mfa_store.upsert_mfa(
            UserMfa(
                user_id=user_id,
                mfa_enabled=False,  # enabled on first successful verify
                mfa_secret_encrypted=encrypted,
                backup_codes=[hash_backup_code(c) for c in backup_codes],
                verified_at=None,
                created_at=created_at,
            )
        )
        return MfaSetup(
            secret=secret,
            qr_code_url=self._totp.provisioning_uri(email=str(user.email), secret=secret),
            backup_codes=backup_codes,
        )

    def verify_mfa(self, *, user_id: str, code: str) -> MfaVerifyResponse:
        """Verify a TOTP code; enable MFA on first success (AGENTS_16 §2.5)."""
        if self._mfa_store is None or self._totp is None:
            raise AuthError("MFA not available on this store", status=503)
        mfa = self._mfa_store.get_mfa(user_id)
        if mfa is None or not mfa.mfa_secret_encrypted:
            raise AuthError("MFA not set up for this account", status=400)
        secret = self._decrypt_mfa_secret(mfa.mfa_secret_encrypted)
        # ponytail: don't track replay for the enrollment verify step
        ok = self._totp.verify(secret=secret, code=code)
        if ok and not mfa.mfa_enabled:
            self._mfa_store.upsert_mfa(
                mfa.model_copy(update={"mfa_enabled": True, "verified_at": _now_iso()})
            )
            _audit_event("mfa_enabled", user_id=user_id)
        elif not ok:
            # During enrollment (mfa_enabled=False), reject backup codes —
            # they should only be consumed after MFA is fully enabled.
            if not mfa.mfa_enabled:
                return MfaVerifyResponse(
                    verified=False, recovery_codes_remaining=len(mfa.backup_codes)
                )
            if not self._mfa_store.consume_backup_code(user_id, code):
                return MfaVerifyResponse(
                    verified=False, recovery_codes_remaining=len(mfa.backup_codes)
                )
        return MfaVerifyResponse(verified=True, recovery_codes_remaining=len(mfa.backup_codes))

    def disable_mfa(self, *, user_id: str, password: str, code: str) -> bool:
        """Disable MFA: verify password + a valid TOTP/backup code (§2.5)."""
        if self._mfa_store is None:
            raise AuthError("MFA not available on this store", status=503)
        user = self._store.get_user(user_id)
        if user is None or not user.password_hash:
            raise AuthError("invalid credentials", status=401)
        if not self._passwords.verify(user.password_hash, password):
            raise AuthError("invalid credentials", status=401)
        mfa = self._mfa_store.get_mfa(user_id)
        if mfa is None:
            return True  # already disabled
        # Require a valid TOTP code OR a backup code.
        if mfa.mfa_secret_encrypted and self._totp is not None:
            secret = self._decrypt_mfa_secret(mfa.mfa_secret_encrypted)
            if self._totp.verify(secret=secret, code=code, user_id=user_id):
                self._mfa_store.delete_mfa(user_id)
                _audit_event("mfa_disabled", user_id=user_id)
                return True
        if self._mfa_store.consume_backup_code(user_id, code):
            self._mfa_store.delete_mfa(user_id)
            _audit_event("mfa_disabled", user_id=user_id)
            return True
        raise AuthError("invalid MFA code", status=401)

    def regenerate_backup_codes(self, *, user_id: str, password: str) -> list[str]:
        """Regenerate the backup codes (§2.5 ``POST /auth/mfa/backup-codes``)."""
        if self._mfa_store is None or self._totp is None:
            raise AuthError("MFA not available on this store", status=503)
        user = self._store.get_user(user_id)
        if user is None or not user.password_hash:
            raise AuthError("invalid credentials", status=401)
        if not self._passwords.verify(user.password_hash, password):
            raise AuthError("invalid credentials", status=401)
        mfa = self._mfa_store.get_mfa(user_id)
        if mfa is None:
            raise AuthError("MFA not set up for this account", status=400)
        codes = self._totp.generate_backup_codes()
        self._mfa_store.upsert_mfa(
            mfa.model_copy(update={"backup_codes": [hash_backup_code(c) for c in codes]})
        )
        return codes

    def _encrypt_mfa_secret(self, secret: str) -> str:
        from fany_auth.services.crypto import encrypt

        return encrypt(secret, key=self._settings.mfa_encryption_key, salt=b"fany-auth-mfa-salt")

    def _decrypt_mfa_secret(self, envelope: str) -> str:
        from fany_auth.services.crypto import decrypt

        try:
            return decrypt(
                envelope, key=self._settings.mfa_encryption_key, salt=b"fany-auth-mfa-salt"
            )
        except ValueError as exc:
            raise AuthError("MFA secret unreadable", status=500) from exc

    # ----------------------------------------------------------- SSO (AGENTS_16 §2.8)

    def sso_login_url(self, *, org_slug: str, relay_state: str | None = None) -> str:
        """Build the IdP redirect URL for ``GET /auth/sso/{slug}`` (§2.5)."""
        if self._mfa_store is None:
            raise AuthError("SSO not available on this store", status=503)
        config = self._resolve_sso_for_org(org_slug)
        if config.provider_type == "saml":
            if self._saml is None:
                raise AuthError("SAML service not configured", status=503)
            payload = self._decrypt_sso_config(config.config_encrypted)
            return self._saml.get_login_url(config=payload, relay_state=relay_state)
        if self._oidc is None:
            raise AuthError("OIDC service not configured", status=503)
        payload = self._decrypt_sso_config(config.config_encrypted)
        state = relay_state or org_slug
        return self._oidc.get_authorize_url(
            config=payload,
            redirect_uri=self._settings.oidc_redirect_uri,
            state=state,
        )

    def sso_callback(
        self,
        *,
        org_slug: str,
        saml_response_b64: str | None = None,
        oidc_code: str | None = None,
    ) -> TokenPair:
        """Complete an SSO flow + issue tokens (AGENTS_16 §2.5 callback)."""
        if self._mfa_store is None:
            raise AuthError("SSO not available on this store", status=503)
        config = self._resolve_sso_for_org(org_slug)
        if config.provider_type == "saml":
            if self._saml is None:
                raise AuthError("SAML service not configured", status=503)
            payload = self._decrypt_sso_config(config.config_encrypted)
            result = self._saml.process_response(
                config=payload, saml_response_b64=saml_response_b64 or ""
            )
            name_id = str(result.get("name_id", ""))
            email = self._sso_attribute(result, config.attribute_mapping.email)
            name = self._sso_attribute(result, config.attribute_mapping.name)
            return self._issue_sso_tokens(
                provider_id=name_id, email=email, name=name, org_id=str(config.organization_id)
            )
        if self._oidc is None:
            raise AuthError("OIDC service not configured", status=503)
        if not oidc_code:
            raise AuthError("missing OIDC code", status=400)
        payload = self._decrypt_sso_config(config.config_encrypted)
        tokens = self._oidc.exchange_code(
            config=payload,
            code=oidc_code,
            redirect_uri=self._settings.oidc_redirect_uri,
        )
        info = self._oidc.fetch_userinfo(
            config=payload, access_token=str(tokens.get("access_token", ""))
        )
        return self._issue_sso_tokens(
            provider_id=info.sub,
            email=info.email,
            name=info.name,
            org_id=str(config.organization_id),
        )

    def _issue_sso_tokens(
        self, *, provider_id: str, email: str | None, name: str | None, org_id: str
    ) -> TokenPair:
        if not provider_id:
            raise AuthError("SSO response missing subject", status=400)
        user = self._store.get_user_by_provider(provider="sso", provider_id=provider_id)
        is_new = False
        if user is None and email:
            user = self._store.get_user_by_email(email)
        if user is None:
            if not email:
                raise AuthError("SSO response missing email", status=400)
            user = self._store.create_user(
                UserCreate(
                    email=email,
                    name=name,
                    role="analyst",
                    organization_id=org_id,
                    auth_provider="sso",
                    provider_id=provider_id,
                )
            )
            is_new = True
        if user.status == "inactive":
            raise AuthError("account is inactive", status=403)
        pair = self._issue_tokens(user)
        return pair.model_copy(update={"is_new_user": is_new})

    def _resolve_sso_for_org(self, org_slug: str) -> SsoConfiguration:
        # ``org_slug`` is the organization id (the admin service owns slugs;
        # v1 uses the org id as the slug). A production upgrade resolves the
        # slug -> org_id via the admin service.
        store = self._mfa_store
        if store is None:
            raise AuthError("SSO not available on this store", status=503)
        configs = store.list_sso_configurations(organization_id=org_slug)
        if not configs:
            raise AuthError("no SSO configured for organization", status=404)
        enabled = [c for c in configs if c.enabled]
        if not enabled:
            raise AuthError("SSO is disabled for organization", status=403)
        return enabled[0]

    def _decrypt_sso_config(self, envelope: str) -> SsoConfigPayload:
        import json

        from fany_auth.services.crypto import decrypt

        try:
            plaintext = decrypt(
                envelope, key=self._settings.sso_encryption_key, salt=b"fany-auth-sso-salt"
            )
        except ValueError as exc:
            raise AuthError("SSO config unreadable", status=500) from exc
        return SsoConfigPayload.model_validate(json.loads(plaintext))

    @staticmethod
    def _sso_attribute(result: dict[str, object], name: str) -> str | None:
        attrs = result.get("attributes") or {}
        if isinstance(attrs, dict):
            values = attrs.get(name)
            if isinstance(values, list) and values:
                return str(values[0])
            if isinstance(values, str):
                return values
        return None

    # --------------------------------------------------------------- helpers

    def _issue_tokens(
        self,
        user: User,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenPair:
        access_token = create_access_token(
            user_id=user.id,
            email=str(user.email),
            role=user.role,
            org_id=user.organization_id,
            settings=self._settings,
        )
        # Issue the refresh token, then persist exactly one session row whose
        # hash matches the token the caller receives. The ``sid`` claim is
        # informational; sessions are looked up by token hash (single-use
        # rotation on refresh), so one row is enough.
        refresh_token = create_refresh_token(
            user_id=user.id,
            session_id="",
            settings=self._settings,
        )
        self._sessions.create(
            user_id=user.id,
            refresh_token=refresh_token,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=self._settings.access_token_expire_minutes * 60,
            user=_to_public(user),
        )


__all__ = ["AuthError", "AuthService", "MfaRequiredError"]
