"""Auth store protocol (AGENTS_15 §2.2 + AGENTS_16 §2.2).

The store owns the ``users``, ``sessions``, ``password_resets``,
``user_mfa`` and ``sso_configurations`` tables. The ``organizations`` table
is owned by the admin service (AGENTS_14); the auth store reads org name +
id via the user row it stores (mirroring the ``organization_name``
denormalisation the admin service uses).

The MFA + SSO persistence surface (AGENTS_16 §2.2) is an additive extension
of the AGENTS_15 protocol; existing stores that do not implement it raise
``NotImplementedError`` from the MFA/SSO methods so the auth service boots on
the AGENTS_15 backends unchanged while the AGENTS_16 routes opt in.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from fany_auth.models.mfa import UserMfa
from fany_auth.models.sso import (
    AttributeMapping,
    SsoConfiguration,
    SsoProviderType,
)
from fany_auth.models.user import Role, User, UserCreate, UserUpdate


@runtime_checkable
class AuthStore(Protocol):
    """Persistence for users, password resets, MFA, and SSO configs."""

    # --- users -----------------------------------------------------------
    def get_user(self, user_id: str) -> User | None: ...

    def get_user_by_email(self, email: str) -> User | None: ...

    def get_user_by_provider(self, *, provider: str, provider_id: str) -> User | None: ...

    def create_user(self, payload: UserCreate) -> User: ...

    def update_user(self, user_id: str, patch: UserUpdate) -> User: ...

    def set_password_hash(self, user_id: str, password_hash: str) -> User: ...

    # --- password resets -------------------------------------------------
    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str) -> str: ...

    def consume_password_reset(self, token_hash: str) -> str | None:
        """Consume a reset token; return the user id if valid, else None."""

    # --- email verification (S5) ----------------------------------------
    def create_email_verification(
        self, *, user_id: str, token_hash: str, expires_at: str
    ) -> str: ...

    def consume_email_verification(self, token_hash: str) -> str | None:
        """Consume a verification token; return the user id if valid, else None."""

    # --- MFA (AGENTS_16 §2.2) -------------------------------------------
    def get_mfa(self, user_id: str) -> UserMfa | None: ...

    def upsert_mfa(self, mfa: UserMfa) -> UserMfa: ...

    def delete_mfa(self, user_id: str) -> bool: ...

    def consume_backup_code(self, user_id: str, code: str) -> bool:
        """Verify + consume a backup code (single-use); return True if valid."""

    # --- SSO (AGENTS_16 §2.2) -------------------------------------------
    def get_sso_configuration(self, configuration_id: str) -> SsoConfiguration | None: ...

    def list_sso_configurations(self, *, organization_id: str) -> list[SsoConfiguration]: ...

    def list_all_sso_configurations(self) -> list[SsoConfiguration]:
        """List every SSO configuration across orgs (admin UI §2.9)."""

    def create_sso_configuration(
        self,
        *,
        organization_id: str,
        provider_type: SsoProviderType,
        name: str,
        config_encrypted: str,
        attribute_mapping: AttributeMapping,
        enabled: bool,
    ) -> SsoConfiguration: ...

    def update_sso_configuration(
        self,
        configuration_id: str,
        *,
        provider_type: SsoProviderType | None,
        name: str | None,
        config_encrypted: str | None,
        attribute_mapping: AttributeMapping | None,
        enabled: bool | None,
    ) -> SsoConfiguration: ...

    def delete_sso_configuration(self, configuration_id: str) -> bool: ...

    def close(self) -> None: ...


__all__ = ["AuthStore", "Role"]
