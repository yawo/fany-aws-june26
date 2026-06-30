"""Shared fixtures for settings service tests (AGENTS_13).

Hermetic: in-memory preference store, no live postgres. The settings FastAPI
app runs for real so the GET/PUT contracts are genuinely exercised.
"""

from __future__ import annotations

import pytest
from fany_settings import InMemoryPreferenceStore, create_app
from fastapi.testclient import TestClient

USER = "01J0USER000000000000000001"
USER_WITH_PREFS = "01J0USER000000000000000002"


@pytest.fixture
def store() -> InMemoryPreferenceStore:
    return InMemoryPreferenceStore()


@pytest.fixture
def client(store: InMemoryPreferenceStore) -> TestClient:
    app = create_app(store=store)
    return TestClient(app)


@pytest.fixture
def new_user() -> str:
    return USER


@pytest.fixture
def user_with_prefs() -> str:
    return USER_WITH_PREFS


def headers(user_id: str) -> dict[str, str]:
    return {"X-User-Id": user_id}
