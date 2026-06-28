"""Year-two data-room placeholders always return 503 in year one."""

from __future__ import annotations

from fany_ingestion import create_app
from fastapi.testclient import TestClient


def _client() -> TestClient:
    return TestClient(create_app())


def test_providers_returns_503() -> None:
    r = _client().get("/data-room/providers")
    assert r.status_code == 503
    body = r.json()
    assert body["providers"] == []
    assert "year two" in body["message"].lower()
    assert body["retry_after"]


def test_connect_returns_503() -> None:
    r = _client().post("/data-room/connect")
    assert r.status_code == 503
    assert r.json()["providers"] == []
