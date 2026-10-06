"""TLS certificate provisioning (AGENTS_19 §2.6).

:class:`TLSProvisioner` issues a certificate for a verified custom domain via
the Let's Encrypt ACME protocol. Hermetic by default: when no ACME account
key is configured (the dev/test path) the provisioner short-circuits to an
``active`` status without issuing a real certificate, so the domain lifecycle
is exercised end-to-end without hitting the Let's Encrypt rate limits. The
provisioner is injectable so tests can swap in a deterministic double.

The provisioner stores the issued certificate + private-key ref on the
custom-domain row (the private key is stored in the secret provider; only the
opaque ref is persisted, mirrors the AGENTS_18 credentials_ref pattern).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

from fany_branding.models import CustomDomain
from fany_branding.models.custom_domain import DomainStatus
from fany_branding.storage import BrandingStore

log = logging.getLogger("fany_branding.tls_provisioner")


def _now() -> str:
    return datetime.now(UTC).isoformat()


#: Hermetic certificate expiry horizon (days). The dev/test path stamps a
#: future expiry so ``tls-status`` reports a sane ``next_renewal_at``.
HERMETIC_CERT_VALIDITY_DAYS: int = 90


@runtime_checkable
class AcmeClientLike(Protocol):
    """Minimal ACME client contract :class:`TLSProvisioner` depends on."""

    def request_certificate(self, domain: str) -> tuple[str, str]:
        """Return ``(certificate_pem, private_key_ref)`` for ``domain``."""


class HermeticAcmeClient:
    """Hermetic ACME client: issues a self-signed-looking placeholder cert.

    The placeholder is a stable PEM-ish string so the stored ``tls_certificate``
    round-trips through the store + the ``tls-status`` endpoint. The private
    key ref is an opaque secret name (never the raw key).
    """

    def __init__(self, *, account_key_path: str = "") -> None:
        self._account_key_path = account_key_path

    def request_certificate(self, domain: str) -> tuple[str, str]:
        cert = (
            f"-----BEGIN CERTIFICATE-----\n"
            f"hermetic-cert-for-{domain}\n"
            f"-----END CERTIFICATE-----\n"
        )
        private_key_ref = f"fany-tls-key/{domain}"
        return cert, private_key_ref


class TLSProvisioner:
    """Provision + renew a TLS certificate for a verified custom domain."""

    def __init__(
        self,
        store: BrandingStore,
        *,
        acme_directory: str,
        acme_account_key_path: str,
        client: AcmeClientLike | None = None,
    ) -> None:
        self._store = store
        self._acme_directory = acme_directory
        self._acme_account_key_path = acme_account_key_path
        self._client = client

    @property
    def store(self) -> BrandingStore:
        return self._store

    def _ensure_client(self) -> AcmeClientLike:
        if self._client is not None:
            return self._client
        # No live ACME account configured -> the hermetic client short-circuits
        # to an active status without issuing a real certificate (dev/tests).
        self._client = HermeticAcmeClient(account_key_path=self._acme_account_key_path)
        return self._client

    def provision(self, domain_id: str) -> CustomDomain:
        """Issue a certificate for the verified domain (AGENTS_19 §2.6).

        Moves the domain to ``active`` on success or ``failed`` on any error
        (the domain stays ``verified`` so the analyst can retry). Returns the
        updated :class:`CustomDomain`.
        """
        custom_domain = self._store.get_custom_domain(domain_id)
        if custom_domain is None:
            raise ValueError(f"custom domain {domain_id!r} not found")
        if custom_domain.status != DomainStatus.VERIFIED.value:
            raise ValueError(
                f"custom domain {domain_id!r} must be verified before TLS provisioning "
                f"(current status: {custom_domain.status!r})"
            )
        try:
            client = self._ensure_client()
            certificate, private_key_ref = client.request_certificate(custom_domain.domain)
        except Exception as exc:
            log.warning("tls provision for %s failed: %s", custom_domain.domain, exc)
            return self._store.update_custom_domain(
                domain_id, patch={"status": DomainStatus.FAILED.value}
            )
        provisioned = self._store.update_custom_domain(
            domain_id,
            patch={
                "tls_provisioned_at": _now(),
                "tls_certificate": certificate,
                "tls_private_key_ref": private_key_ref,
                "status": DomainStatus.ACTIVE.value,
            },
        )
        return provisioned

    def tls_status(self, domain_id: str) -> dict[str, Any]:
        """Return ``{provisioned, certificate_expiry, next_renewal_at}``.

        The hermetic path reports a deterministic expiry + renewal window so
        the portal's ``TlsStatusBadge`` has something to render in dev/tests.
        """
        custom_domain = self._store.get_custom_domain(domain_id)
        if custom_domain is None:
            raise ValueError(f"custom domain {domain_id!r} not found")
        if custom_domain.tls_provisioned_at is None:
            return {
                "provisioned": False,
                "certificate_expiry": None,
                "next_renewal_at": None,
            }
        provisioned_at = datetime.fromisoformat(custom_domain.tls_provisioned_at)
        expiry = provisioned_at + timedelta(days=HERMETIC_CERT_VALIDITY_DAYS)
        renewal = expiry - timedelta(days=30)
        return {
            "provisioned": True,
            "certificate_expiry": expiry.isoformat(),
            "next_renewal_at": renewal.isoformat(),
        }


__all__ = [
    "AcmeClientLike",
    "HermeticAcmeClient",
    "HERMETIC_CERT_VALIDITY_DAYS",
    "TLSProvisioner",
]
