"""Shared fixtures for notifications service tests (PLAN_ADDITION_1 §15).

Hermetic: in-memory notification store, no live postgres. The notifications
FastAPI app runs for real so the §15.3 contracts are genuinely exercised.
"""

from __future__ import annotations

import pytest
from fany_config import new_id
from fany_notifications import InMemoryNotificationStore, create_app
from fastapi.testclient import TestClient

ADMIN = "01HK153X000000000000000008"  # mirrors AGENTS_14/15 admin seed


@pytest.fixture
def store() -> InMemoryNotificationStore:
    return InMemoryNotificationStore()


@pytest.fixture
def client(store: InMemoryNotificationStore) -> TestClient:
    app = create_app(store=store)
    return TestClient(app)


@pytest.fixture
def user_id() -> str:
    return new_id()


@pytest.fixture
def admin_id() -> str:
    return ADMIN


def headers(user_id: str, role: str = "analyst") -> dict[str, str]:
    return {"X-User-Id": user_id, "X-User-Role": role}
