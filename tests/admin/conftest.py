"""Shared fixtures for admin-service tests (AGENTS_14).

Hermetic: in-memory admin store + null AGENTS_08 audit sink. The admin FastAPI
app runs for real so the /admin/* contracts are genuinely exercised, including
the RBAC seam (401 without headers, 403 for non-admin, 200 for admin).
"""

from __future__ import annotations

import pytest
from fany_admin import InMemoryAdminStore, NullAuditEventSink, create_app
from fany_admin.services.audit_emitter import AuditEventSink
from fastapi.testclient import TestClient

ADMIN_USER = "01HK153X000000000000000008"  # seeded admin (repository.py)
ANALYST_USER = "01HK153X000000000000000010"  # a non-admin principal


@pytest.fixture
def store() -> InMemoryAdminStore:
    return InMemoryAdminStore()


@pytest.fixture
def sink() -> AuditEventSink:
    return NullAuditEventSink()


@pytest.fixture
def client(store: InMemoryAdminStore, sink: AuditEventSink) -> TestClient:
    app = create_app(store=store, sink=sink)
    return TestClient(app)


@pytest.fixture
def admin_user() -> str:
    return ADMIN_USER


@pytest.fixture
def analyst_user() -> str:
    return ANALYST_USER


def admin_headers(user_id: str = ADMIN_USER) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "admin"}


def analyst_headers(user_id: str = ANALYST_USER) -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": "analyst"}
