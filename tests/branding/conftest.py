"""Shared fixtures for branding-service tests (AGENTS_19).

Hermetic: in-memory branding store + hermetic logo store + hermetic ACME
client. The branding FastAPI app runs for real so the /settings/* contracts
are genuinely exercised, including the RBAC seam (401 without headers, 404
for cross-org access).

The DNS resolver is injected as a deterministic double so the domain
verification contract is exercised without a live DNS lookup (mirrors the
AGENTS_18 mock-provider pattern).
"""

from __future__ import annotations

import pytest
from fany_branding import (
    DomainVerifier,
    EmailTemplateRenderer,
    InMemoryBrandingStore,
    InMemoryLogoStore,
    TLSProvisioner,
    create_app,
)
from fastapi.testclient import TestClient

#: Org id shared with the AGENTS_14/15/16/17/18 seeds so the branding service
#: agrees on the same default org in dev.
SEED_ORG_ID = "01HK153X000000000000000009"
ADMIN_USER = "01HK153X000000000000000008"  # seeded admin (admin store)
ANALYST_USER = "01HK153X000000000000000010"  # seeded analyst (admin store)


class MockDnsResolver:
    """Deterministic DNS resolver double (AGENTS_19 §5 ``mock_dns``).

    Records TXT + CNAME records the test publishes, then returns them via the
    ``resolve(name, rdtype)`` contract :class:`DomainVerifier` depends on.
    """

    def __init__(self) -> None:
        self._txt: dict[str, str] = {}
        self._cname: dict[str, str] = {}

    def add_txt_record(self, name: str, value: str) -> None:
        self._txt[name] = value

    def add_cname_record(self, name: str, value: str) -> None:
        self._cname[name] = value

    def resolve(self, name: str, rdtype: str) -> list[str]:
        if rdtype == "TXT":
            value = self._txt.get(name)
            return [value] if value is not None else []
        if rdtype == "CNAME":
            value = self._cname.get(name)
            return [value] if value is not None else []
        return []


@pytest.fixture
def store() -> InMemoryBrandingStore:
    return InMemoryBrandingStore()


@pytest.fixture
def logo_store() -> InMemoryLogoStore:
    return InMemoryLogoStore()


@pytest.fixture
def mock_dns() -> MockDnsResolver:
    return MockDnsResolver()


@pytest.fixture
def client(
    store: InMemoryBrandingStore,
    logo_store: InMemoryLogoStore,
    mock_dns: MockDnsResolver,
) -> TestClient:
    verifier = DomainVerifier(
        store,
        custom_domain_base="custom.fany.ai",
        resolver=mock_dns,
    )
    tls_provisioner = TLSProvisioner(
        store,
        acme_directory="https://acme-v02.api.letsencrypt.org/directory",
        acme_account_key_path="",
    )
    renderer = EmailTemplateRenderer(store)
    app = create_app(
        store=store,
        logo_store=logo_store,
        verifier=verifier,
        tls_provisioner=tls_provisioner,
        renderer=renderer,
    )
    return TestClient(app)


def admin_headers(user_id: str = ADMIN_USER, org_id: str = SEED_ORG_ID) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "admin", "X-User-Org": org_id}


def analyst_headers(user_id: str = ANALYST_USER, org_id: str = SEED_ORG_ID) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "analyst", "X-User-Org": org_id}


def other_org_headers(user_id: str = ANALYST_USER) -> dict[str, str]:
    return {
        "X-User-Id": user_id,
        "X-User-Role": "analyst",
        "X-User-Org": "01HK153X000000000000000099",
    }


__all__ = [
    "ADMIN_USER",
    "ANALYST_USER",
    "MockDnsResolver",
    "SEED_ORG_ID",
    "admin_headers",
    "analyst_headers",
    "other_org_headers",
]
