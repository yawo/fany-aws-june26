"""Shared service-layer errors (AGENTS_19).

Kept in a separate module so the service layer + route layer can both depend
on :class:`BrandingError` without a circular import (the route layer imports
the error, the service layer raises it).
"""

from __future__ import annotations


class BrandingError(Exception):
    """Base branding error (routes map these to 4xx)."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class LogoTooLargeError(BrandingError):
    """Raised when an uploaded logo exceeds the configured size limit."""

    def __init__(self, message: str = "logo exceeds the maximum allowed size") -> None:
        super().__init__(message, status=413)


class UnsupportedLogoTypeError(BrandingError):
    """Raised when an uploaded logo has an unsupported content type."""

    def __init__(self, content_type: str) -> None:
        super().__init__(f"unsupported logo content type {content_type!r}", status=415)


class DuplicateDomainError(BrandingError):
    """Raised when a custom domain is already registered."""

    def __init__(self, domain: str) -> None:
        super().__init__(f"domain {domain!r} is already registered", status=409)


class UnknownTemplateTypeError(BrandingError):
    """Raised when an unknown email template type is requested."""

    def __init__(self, template_type: str) -> None:
        super().__init__(f"unknown template type {template_type!r}", status=404)


__all__ = [
    "BrandingError",
    "DuplicateDomainError",
    "LogoTooLargeError",
    "UnknownTemplateTypeError",
    "UnsupportedLogoTypeError",
]
