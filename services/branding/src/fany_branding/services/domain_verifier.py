"""Domain verification (AGENTS_19 §2.5).

:class:`DomainVerifier` creates the DNS verification challenge (TXT +
CNAME records) and verifies the published records resolve. Hermetic by
default: when ``dnspython`` is not installed (or the resolver raises) the
verifier reports the records as not-yet-published so the API stays honest about
its scope (it never fabricates a successful verification). Tests inject a
``resolver`` double so the contract is exercised without a live DNS lookup
(mirrors the AGENTS_18 mock-provider pattern).

Verification checks both records (AGENTS_19 §2.5 + §6 success criterion:
"DNS verification checks TXT and CNAME"); only when both pass does the domain
move to ``verified`` and TLS provisioning get triggered.
"""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from fany_branding.errors import BrandingError
from fany_branding.models import CustomDomain, DnsInstructions
from fany_branding.models.custom_domain import TXT_PREFIX, DomainStatus
from fany_branding.storage import BrandingStore

log = logging.getLogger("fany_branding.domain_verifier")


def _now() -> str:
    return datetime.now(UTC).isoformat()


@runtime_checkable
class DnsResolverLike(Protocol):
    """Minimal resolver contract :class:`DomainVerifier` depends on.

    Mirrors the subset of ``dns.resolver.Resolver`` the verifier uses so tests
    can swap in a deterministic double without ``dnspython`` installed.
    """

    def resolve(self, name: str, rdtype: str) -> list[str]: ...


class _LiveDnsResolver:  # pragma: no cover - integration only
    """Thin wrapper over ``dns.resolver`` so the verifier can lazy-import it.

    Constructed lazily so the branding service boots without ``dnspython``
    installed (dev/test path uses the injected double).
    """

    def __init__(self) -> None:
        import dns.resolver

        self._resolver = dns.resolver.Resolver()
        self._resolver.timeout = 10
        self._resolver.lifetime = 10

    def resolve(self, name: str, rdtype: str) -> list[str]:
        try:
            answers = self._resolver.resolve(name, rdtype)
        except Exception as exc:
            log.debug("dns resolve %s %s failed: %s", name, rdtype, exc)
            return []
        return [str(rdata) for rdata in answers]


class DomainVerifier:
    """Create + verify the DNS challenge for a custom domain (AGENTS_19 §2.5)."""

    def __init__(
        self,
        store: BrandingStore,
        *,
        custom_domain_base: str,
        resolver: DnsResolverLike | None = None,
    ) -> None:
        self._store = store
        self._custom_domain_base = custom_domain_base
        self._resolver = resolver

    @property
    def store(self) -> BrandingStore:
        return self._store

    def _ensure_resolver(self) -> DnsResolverLike:
        if self._resolver is not None:
            return self._resolver
        self._resolver = _LiveDnsResolver()  # pragma: no cover - integration only
        return self._resolver

    def create_verification(
        self,
        *,
        organization_id: str,
        domain: str,
    ) -> tuple[CustomDomain, DnsInstructions, str]:
        """Create the verification challenge for ``domain`` (AGENTS_19 §2.5).

        Returns the persisted :class:`CustomDomain`, the TXT ``DnsInstructions``
        the analyst must publish, and the ``cname_target`` they must point the
        domain at. Re-issuing a verification token for an existing pending
        domain is supported (the analyst re-publishes + re-verifies).
        """
        token = secrets.token_urlsafe(32)
        cname_target = f"{organization_id[:8]}.{self._custom_domain_base}"
        custom_domain = self._store.create_custom_domain(
            organization_id=organization_id,
            domain=domain,
            verification_token=token,
            cname_target=cname_target,
        )
        dns_instructions = DnsInstructions(
            type="TXT",
            name=TXT_PREFIX,
            value=token,
        )
        return custom_domain, dns_instructions, cname_target

    def verify(self, domain_id: str) -> dict[str, Any]:
        """Verify the published TXT + CNAME records (AGENTS_19 §2.5).

        Returns ``{verified, status, dns_records, next_step}``. The verifier
        never fabricates a success: when a record is not yet published it
        reports ``verified=False`` + a ``next_step`` explaining what to do.
        """
        custom_domain = self._store.get_custom_domain(domain_id)
        if custom_domain is None:
            raise BrandingError(f"custom domain {domain_id!r} not found", status=404)
        resolver = self._ensure_resolver()
        txt_verified = self._check_txt_record(
            custom_domain.domain, custom_domain.verification_token, resolver
        )
        cname_verified = self._check_cname_record(
            custom_domain.domain, custom_domain.cname_target, resolver
        )
        dns_records: list[DnsInstructions] = [
            DnsInstructions(
                type="TXT",
                name=f"{TXT_PREFIX}.{custom_domain.domain}",
                value=custom_domain.verification_token,
            ),
            DnsInstructions(
                type="CNAME",
                name=custom_domain.domain,
                value=custom_domain.cname_target,
            ),
        ]
        if txt_verified and cname_verified:
            custom_domain = self._store.update_custom_domain(
                domain_id,
                patch={
                    "verified_at": _now(),
                    "status": DomainStatus.VERIFIED.value,
                },
            )
            return {
                "verified": True,
                "status": custom_domain.status,
                "dns_records": dns_records,
                "next_step": "TLS certificate provisioning will begin automatically.",
            }
        missing: list[str] = []
        if not txt_verified:
            missing.append("TXT record _fany-verify.<your-domain> has not propagated.")
        if not cname_verified:
            missing.append("CNAME record <your-domain> -> <cname_target> has not propagated.")
        return {
            "verified": False,
            "status": custom_domain.status,
            "dns_records": dns_records,
            "next_step": " ".join(missing) if missing else None,
        }

    def _check_txt_record(
        self,
        domain: str,
        expected_token: str,
        resolver: DnsResolverLike,
    ) -> bool:
        name = f"{TXT_PREFIX}.{domain}"
        answers = resolver.resolve(name, "TXT")
        for rdata in answers:
            if expected_token in rdata:
                return True
        return False

    def _check_cname_record(
        self,
        domain: str,
        expected_target: str,
        resolver: DnsResolverLike,
    ) -> bool:
        answers = resolver.resolve(domain, "CNAME")
        for rdata in answers:
            if expected_target in rdata.rstrip("."):
                return True
        return False


__all__ = ["DnsResolverLike", "DomainVerifier"]
