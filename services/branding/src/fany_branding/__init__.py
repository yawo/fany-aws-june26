"""fany-branding: white-label / branding service (AGENTS_19).

Custom branding, custom domains (DNS + TLS), and email templates for
white-label deployments. Hermetic by default: in-memory branding store +
hermetic logo store + hermetic ACME client when no live postgres / MinIO /
Let's Encrypt account is configured (mirrors AGENTS_08/13/14/15/16/17/18).

Public surface:
    create_app              — FastAPI app (``/settings/*`` + ``/branding/assets/*``).
    BrandingSettings        — env-driven branding service settings.
    BrandingStore           — branding persistence protocol.
    InMemoryBrandingStore   — hermetic tests + dev backend.
    PostgresBrandingStore   — production backend (lazy; schema in
                                ``infra/init/branding_schema.sql``).
    LogoStore               — logo object-storage protocol.
    InMemoryLogoStore       — hermetic logo store (bytes in-process).
    MinioLogoStore          — production logo store (MinIO; lazy).
    BrandResolver           — resolve a brand config for an org / custom domain.
    DomainVerifier          — create + verify the DNS challenge.
    TLSProvisioner          — issue + renew a Let's Encrypt certificate.
    EmailTemplateRenderer   — render an org-scoped email template (Jinja2).
    BrandingPrincipal       — principal resolved from BFF-stamped headers.
"""

from __future__ import annotations

from fany_branding.api import create_app
from fany_branding.auth import BrandingPrincipal, require_admin, require_principal
from fany_branding.errors import BrandingError
from fany_branding.models import (
    ASSET_TYPES,
    EMAIL_TEMPLATE_TYPES,
    TXT_PREFIX,
    BrandAsset,
    BrandConfigResponse,
    BrandConfiguration,
    CreateDomainRequest,
    CreateDomainResponse,
    CustomDomain,
    CustomEmailTemplate,
    DnsInstructions,
    DomainListItem,
    DomainListResponse,
    DomainStatus,
    EmailTemplateListItem,
    EmailTemplateListResponse,
    EmailTemplateResponse,
    LogoUploadResponse,
    PreviewEmailTemplateRequest,
    PreviewEmailTemplateResponse,
    TlsStatusResponse,
    UpdateBrandConfigRequest,
    UpdateEmailTemplateRequest,
    VerifyDomainResponse,
)
from fany_branding.services import (
    DEFAULT_TEMPLATES,
    BrandResolver,
    DomainVerifier,
    EmailTemplateRenderer,
    TLSProvisioner,
    extract_variables,
    get_default_brand,
)
from fany_branding.settings import BrandingSettings
from fany_branding.storage import (
    BrandingStore,
    InMemoryBrandingStore,
    PostgresBrandingStore,
    build_store,
)
from fany_branding.storage.logo_store import (
    InMemoryLogoStore,
    LogoStore,
    MinioLogoStore,
    build_logo_store,
)

__all__ = [
    "ASSET_TYPES",
    "BrandAsset",
    "BrandConfigResponse",
    "BrandConfiguration",
    "BrandingError",
    "BrandingPrincipal",
    "BrandingSettings",
    "BrandingStore",
    "BrandResolver",
    "CreateDomainRequest",
    "CreateDomainResponse",
    "CustomDomain",
    "CustomEmailTemplate",
    "DEFAULT_TEMPLATES",
    "DnsInstructions",
    "DomainListItem",
    "DomainListResponse",
    "DomainStatus",
    "DomainVerifier",
    "EMAIL_TEMPLATE_TYPES",
    "EmailTemplateListItem",
    "EmailTemplateListResponse",
    "EmailTemplateResponse",
    "EmailTemplateRenderer",
    "InMemoryBrandingStore",
    "InMemoryLogoStore",
    "LogoStore",
    "LogoUploadResponse",
    "MinioLogoStore",
    "PostgresBrandingStore",
    "PreviewEmailTemplateRequest",
    "PreviewEmailTemplateResponse",
    "TLSProvisioner",
    "TXT_PREFIX",
    "TlsStatusResponse",
    "UpdateBrandConfigRequest",
    "UpdateEmailTemplateRequest",
    "VerifyDomainResponse",
    "build_logo_store",
    "build_store",
    "create_app",
    "extract_variables",
    "get_default_brand",
    "require_admin",
    "require_principal",
]
