"""Branding service models (AGENTS_19 §2.2 + §2.3)."""

from fany_branding.models.brand_asset import ASSET_TYPES, BrandAsset
from fany_branding.models.brand_config import (
    BrandConfigResponse,
    BrandConfiguration,
    LogoUploadResponse,
    UpdateBrandConfigRequest,
)
from fany_branding.models.custom_domain import (
    TXT_PREFIX,
    CreateDomainRequest,
    CreateDomainResponse,
    CustomDomain,
    DnsInstructions,
    DomainListItem,
    DomainListResponse,
    DomainStatus,
    TlsStatusResponse,
    VerifyDomainResponse,
)
from fany_branding.models.email_template import (
    EMAIL_TEMPLATE_TYPES,
    CustomEmailTemplate,
    EmailTemplateListItem,
    EmailTemplateListResponse,
    EmailTemplateResponse,
    PreviewEmailTemplateRequest,
    PreviewEmailTemplateResponse,
    UpdateEmailTemplateRequest,
)

__all__ = [
    "ASSET_TYPES",
    "BrandAsset",
    "BrandConfigResponse",
    "BrandConfiguration",
    "CreateDomainRequest",
    "CreateDomainResponse",
    "CustomDomain",
    "CustomEmailTemplate",
    "DnsInstructions",
    "DomainListItem",
    "DomainListResponse",
    "DomainStatus",
    "EMAIL_TEMPLATE_TYPES",
    "EmailTemplateListItem",
    "EmailTemplateListResponse",
    "EmailTemplateResponse",
    "LogoUploadResponse",
    "PreviewEmailTemplateRequest",
    "PreviewEmailTemplateResponse",
    "TXT_PREFIX",
    "TlsStatusResponse",
    "UpdateBrandConfigRequest",
    "UpdateEmailTemplateRequest",
    "VerifyDomainResponse",
]
