from __future__ import annotations

from fany_obs import build_health_app
from fastapi.testclient import TestClient


def test_healthz_returns_200() -> None:
    app = build_health_app("svc")
    client = TestClient(app)
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["service"] == "svc"


def test_readyz_reflects_ready_fn_true() -> None:
    app = build_health_app("svc", lambda: True)
    client = TestClient(app)
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


def test_readyz_reflects_ready_fn_false() -> None:
    app = build_health_app("svc", lambda: False)
    client = TestClient(app)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["status"] == "not ready"


def test_readyz_when_no_ready_fn_is_ready() -> None:
    app = build_health_app("svc", None)
    client = TestClient(app)
    assert client.get("/readyz").status_code == 200


def test_readyz_swallows_exceptions_as_503() -> None:
    def boom() -> bool:
        raise RuntimeError("db down")

    app = build_health_app("svc", boom)
    client = TestClient(app)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert "db down" in r.text
