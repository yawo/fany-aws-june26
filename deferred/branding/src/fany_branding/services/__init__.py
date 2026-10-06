"""Branding service layer (AGENTS_19 §2.4 + §2.5 + §2.6 + §2.7)."""

from fany_branding.services.brand_resolver import BrandResolver, get_default_brand
from fany_branding.services.domain_verifier import DomainVerifier
from fany_branding.services.template_renderer import (
    DEFAULT_TEMPLATES,
    EmailTemplateRenderer,
    extract_variables,
)
from fany_branding.services.tls_provisioner import TLSProvisioner

__all__ = [
    "BrandResolver",
    "DEFAULT_TEMPLATES",
    "DomainVerifier",
    "EmailTemplateRenderer",
    "TLSProvisioner",
    "extract_variables",
    "get_default_brand",
]
