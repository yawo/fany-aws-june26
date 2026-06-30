"""API key models (AGENTS_18 §2.2 + §2.3 + §2.6).

``APIKey`` mirrors the ``api_keys`` table; ``APIKeyUsage`` mirrors
``api_key_usage``. The models round-trip through both the in-memory store
(hermetic tests) and the postgres backend (production; schema in
``infra/init/integrations_schema.sql``).
"""

from __future__ import annotations

from typing import Any

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

#: Closed API key scope vocabulary (AGENTS_18 §2.3 + §2.6). A scope is the
#: ``<verb>:<resource>`` pair the API key middleware checks against the route's
#: required scope. Mirrors the closed permission vocabulary pattern from
#: AGENTS_14/17 (a finite, audited set rather than free-form strings).
API_KEY_SCOPES: tuple[str, ...] = (
    "read:deals",
    "write:deals",
    "read:analyses",
    "write:analyses",
    "read:documents",
    "write:documents",
    "read:flags",
    "write:flags",
)


class APIKey(BaseModel):
    """One row from ``api_keys`` (AGENTS_18 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    user_id: ULID
    name: str
    key_hash: str
    key_prefix: str
    scopes: list[str] = Field(default_factory=list)
    expires_at: str | None = None
    last_used_at: str | None = None
    enabled: bool = True
    created_at: str


class CreateAPIKeyRequest(BaseModel):
    """Body of ``POST /settings/api-keys`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    scopes: list[str] = Field(default_factory=list)
    expires_at: str | None = None


class CreateAPIKeyResponse(BaseModel):
    """Response of ``POST /settings/api-keys`` (returns the full key once)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    key: str
    key_prefix: str


class APIKeyListItem(BaseModel):
    """One row of ``GET /settings/api-keys`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    key_prefix: str
    scopes: list[str]
    expires_at: str | None = None
    last_used_at: str | None = None
    created_at: str


class APIKeyListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_keys: list[APIKeyListItem]


class APIKeyUsage(BaseModel):
    """One row from ``api_key_usage`` (AGENTS_18 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    api_key_id: ULID
    endpoint: str
    method: str
    status_code: int
    response_time_ms: int | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    created_at: str


class APIKeyUsageListItem(BaseModel):
    """One row of ``GET /settings/api-keys/{id}/usage`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    endpoint: str
    method: str
    status_code: int
    response_time_ms: int | None = None
    created_at: str


class APIKeyUsageResponse(BaseModel):
    """Body of ``GET /settings/api-keys/{id}/usage`` (AGENTS_18 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    usage: list[APIKeyUsageListItem]
    summary: dict[str, Any]


__all__ = [
    "API_KEY_SCOPES",
    "APIKey",
    "APIKeyListItem",
    "APIKeyListResponse",
    "APIKeyUsage",
    "APIKeyUsageListItem",
    "APIKeyUsageResponse",
    "CreateAPIKeyRequest",
    "CreateAPIKeyResponse",
]
