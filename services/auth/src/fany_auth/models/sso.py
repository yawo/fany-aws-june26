"""SSO models (AGENTS_16 §2.2 + §2.5).

Mirrors the ``sso_configurations`` table seeded by
``infra/init/auth_schema.sql``. ``SsoProviderType`` is the closed vocabulary
(SAML/OIDC); the encrypted config blob is provider-specific.
"""

from __future__ import annotations

from typing import Any, Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict

SsoProviderType = Literal["saml", "oidc"]


class AttributeMapping(BaseModel):
    """Maps IdP attributes to fany's user fields (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    email: str = "email"
    name: str = "name"
    groups: str = "groups"


class SsoConfiguration(BaseModel):
    """One row from ``sso_configurations`` (AGENTS_16 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    provider_type: SsoProviderType
    name: str
    config_encrypted: str
    attribute_mapping: AttributeMapping
    enabled: bool = True
    created_at: str
    updated_at: str


class SsoConfigPayload(BaseModel):
    """Decrypted SSO config (provider-specific; never persisted in plaintext)."""

    model_config = ConfigDict(extra="allow")

    # SAML
    entry_point: str | None = None
    certificate: str | None = None
    issuer: str | None = None
    # OIDC
    discovery_url: str | None = None
    client_id: str | None = None
    client_secret: str | None = None


class CreateSsoRequest(BaseModel):
    """``POST /admin/sso`` body (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    organization_id: ULID
    provider_type: SsoProviderType
    name: str
    config: SsoConfigPayload
    attribute_mapping: AttributeMapping = AttributeMapping()
    enabled: bool = True


class UpdateSsoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_type: SsoProviderType | None = None
    name: str | None = None
    config: SsoConfigPayload | None = None
    attribute_mapping: AttributeMapping | None = None
    enabled: bool | None = None


class SsoSessionResponse(BaseModel):
    """``GET /auth/sso/{slug}/callback`` response (AGENTS_16 §2.5)."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900
    user: dict[str, Any] | None = None
    is_new_user: bool = False


__all__ = [
    "AttributeMapping",
    "CreateSsoRequest",
    "SsoConfiguration",
    "SsoConfigPayload",
    "SsoProviderType",
    "SsoSessionResponse",
    "UpdateSsoRequest",
]
