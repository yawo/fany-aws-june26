"""Shared fixtures for integrations-service tests (AGENTS_18).

Hermetic: in-memory integrations store + mock data room providers (no live
postgres / provider tokens). The integrations FastAPI app runs for real so
the /settings/* + /api/v1/* contracts are genuinely exercised, including the
RBAC seam (401 without headers, 403 for cross-org access).
"""

from __future__ import annotations

import os

os.environ.setdefault("FANY_ENV", "dev")

import httpx
import pytest
from fany_integrations import InMemoryIntegrationsStore, create_app
from fastapi.testclient import TestClient

#: Org id shared with the AGENTS_14/15/16/17 seeds so the integrations service
#: agrees on the same default org in dev.
SEED_ORG_ID = "01HK153X000000000000000009"
ADMIN_USER = "01HK153X000000000000000008"  # seeded admin (admin store)
ANALYST_USER = "01HK153X000000000000000010"  # seeded analyst (admin store)
DEAL_ID = "01J0DEAL000000000000000001"


@pytest.fixture
def store() -> InMemoryIntegrationsStore:
    return InMemoryIntegrationsStore()


@pytest.fixture
def client(store: InMemoryIntegrationsStore) -> TestClient:
    app = create_app(store=store)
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


class _MockTransport(httpx.MockTransport):
    """Minimal httpx mock transport that records the request + returns a canned
    response. Used by the webhook dispatcher tests (AGENTS_18 §5).

    Subclasses :class:`httpx.MockTransport` so the dispatcher's
    ``httpx.AsyncClient(transport=...)`` calls the standard async transport
    method (``handle_async_request``) rather than the bare ``__call__``.
    """

    def __init__(self, status_code: int = 200, body: str = "ok") -> None:
        self.status_code = status_code
        self.body = body
        self.calls: list[httpx.Request] = []
        self.last_request: httpx.Request | None = None

        def handler(request: httpx.Request) -> httpx.Response:
            self.calls.append(request)
            self.last_request = request
            return httpx.Response(self.status_code, text=self.body)

        super().__init__(handler)


@pytest.fixture
def mock_http() -> _MockTransport:
    return _MockTransport(status_code=200, body="ok")


@pytest.fixture
def mock_http_failure() -> _MockTransport:
    return _MockTransport(status_code=500, body="boom")


__all__ = [
    "ADMIN_USER",
    "ANALYST_USER",
    "DEAL_ID",
    "SEED_ORG_ID",
    "admin_headers",
    "analyst_headers",
    "other_org_headers",
]
