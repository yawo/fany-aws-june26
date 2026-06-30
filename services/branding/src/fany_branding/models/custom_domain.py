"""Custom domain models (AGENTS_19 §2.2 + §2.3).

``CustomDomain`` mirrors the ``custom_domains`` table; one row per
organization-domain pair. The lifecycle is
``pending -> verified -> active`` (TLS provisioned) or ``failed``.
"""

from __future__ import annotations

from enum import StrEnum

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

MAX_DOMAIN_LEN: int = 255

#: The DNS record an analyst must publish to verify ownership of the domain.
TXT_PREFIX: str = "_fany-verify"


class DomainStatus(StrEnum):
    """Lifecycle states for a custom domain (AGENTS_19 §2.3)."""

    PENDING = "pending"
    VERIFIED = "verified"
    ACTIVE = "active"
    FAILED = "failed"


class CustomDomain(BaseModel):
    """One row from ``custom_domains`` (AGENTS_19 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    organization_id: ULID
    domain: str
    verification_token: str
    cname_target: str
    verified_at: str | None = None
    tls_provisioned_at: str | None = None
    tls_certificate: str | None = None
    tls_private_key_ref: str | None = None
    status: str = DomainStatus.PENDING.value
    created_at: str


class DnsInstructions(BaseModel):
    """One DNS record an analyst must publish (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    type: str
    name: str
    value: str


class CreateDomainRequest(BaseModel):
    """Body of ``POST /settings/domains`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    domain: str = Field(min_length=3, max_length=MAX_DOMAIN_LEN)


class CreateDomainResponse(BaseModel):
    """Response of ``POST /settings/domains`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    domain: str
    verification_token: str
    dns_instructions: DnsInstructions
    cname_target: str


class DomainListItem(BaseModel):
    """One row of ``GET /settings/domains`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    domain: str
    status: str
    verified_at: str | None = None
    tls_provisioned_at: str | None = None
    dns_instructions: DnsInstructions


class DomainListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domains: list[DomainListItem]


class VerifyDomainResponse(BaseModel):
    """Response of ``POST /settings/domains/{id}/verify`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    verified: bool
    status: str
    dns_records: list[DnsInstructions]
    next_step: str | None = None


class TlsStatusResponse(BaseModel):
    """Response of ``GET /settings/domains/{id}/tls-status`` (AGENTS_19 §2.3)."""

    model_config = ConfigDict(extra="forbid")

    provisioned: bool
    certificate_expiry: str | None = None
    next_renewal_at: str | None = None


__all__ = [
    "CreateDomainRequest",
    "CreateDomainResponse",
    "CustomDomain",
    "DnsInstructions",
    "DomainListItem",
    "DomainListResponse",
    "DomainStatus",
    "TlsStatusResponse",
    "TXT_PREFIX",
    "VerifyDomainResponse",
]
