"""System configuration + maintenance mode (AGENTS_14 §2.3 + §8)."""

from __future__ import annotations

import pytest
from fany_admin import InMemoryAdminStore, NullAuditEventSink, create_app
from fastapi.testclient import TestClient

from tests.admin.conftest import admin_headers, analyst_headers


def _system_client() -> TestClient:
    """Build an admin app with a fresh in-memory store + null sink."""
    app = create_app(store=InMemoryAdminStore(), sink=NullAuditEventSink())
    return TestClient(app)


def test_system_status(client) -> None:
    resp = client.get("/admin/system/status", headers=admin_headers())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "services" in data
    assert "overall" in data
    names = {s["name"] for s in data["services"]}
    assert {"ingestion", "graph", "agents", "rules", "models", "output"} <= names


def test_system_storage(client) -> None:
    resp = client.get("/admin/system/storage", headers=admin_headers())
    assert resp.status_code == 200
    data = resp.json()
    assert {"total_bytes", "used_bytes", "available_bytes", "by_type"} <= data.keys()


def test_llm_providers(client) -> None:
    resp = client.get("/admin/system/llm-providers", headers=admin_headers())
    assert resp.status_code == 200
    assert len(resp.json()["providers"]) >= 1


def test_maintenance_toggle(client) -> None:
    # Default: disabled.
    resp = client.get("/admin/system/maintenance", headers=admin_headers())
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False

    # Enable.
    resp = client.put(
        "/admin/system/maintenance",
        json={"enabled": True, "message": "Upgrading", "estimated_duration_minutes": 30},
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is True
    assert resp.json()["message"] == "Upgrading"

    # Now enabled.
    resp = client.get("/admin/system/maintenance", headers=admin_headers())
    assert resp.json()["enabled"] is True

    # Disable.
    resp = client.put(
        "/admin/system/maintenance",
        json={"enabled": False, "message": "", "estimated_duration_minutes": 0},
        headers=admin_headers(),
    )
    assert resp.json()["enabled"] is False


def test_maintenance_non_admin_forbidden(client) -> None:
    resp = client.get("/admin/system/maintenance", headers=analyst_headers())
    assert resp.status_code == 403


def test_licenses_tiers_seeded(client) -> None:
    resp = client.get("/admin/licenses/tiers", headers=admin_headers())
    assert resp.status_code == 200
    names = {t["name"] for t in resp.json()["tiers"]}
    assert {"starter", "professional", "enterprise"} <= names
    # Professional: €2000/mo, 10 deals (PLAN_ADDITION_1 §11.3).
    prof = next(t for t in resp.json()["tiers"] if t["name"] == "professional")
    assert prof["monthly_price_cents"] == 200000
    assert prof["included_deals"] == 10
    assert prof["features"]["portfolio_monitoring"] is True
    assert prof["features"]["sso"] is False


def test_maintenance_blocks_non_admin_access(client) -> None:
    """AGENTS_14 §8: 'Maintenance mode blocks non-admin access'.

    When maintenance is on, every /admin/* endpoint is closed to non-admin
    callers with 503 (so the platform reads 'down for maintenance' to
    analysts) while admins keep working. The toggle endpoint itself stays
    reachable so an admin can always turn maintenance back off, and /healthz
    is never gated.
    """
    from tests.admin.conftest import analyst_headers

    # Turn maintenance on.
    client.put(
        "/admin/system/maintenance",
        json={"enabled": True, "message": "Upgrading", "estimated_duration_minutes": 30},
        headers=admin_headers(),
    )

    # Non-admin callers get 503 (not 403) on every admin endpoint.
    for path in ("/admin/users", "/admin/organizations", "/admin/features"):
        resp = client.get(path, headers=analyst_headers())
        assert resp.status_code == 503, f"{path} returned {resp.status_code}"
        assert resp.json()["maintenance"] is True
        assert "Retry-After" in resp.headers

    # Admins are unaffected.
    assert client.get("/admin/users", headers=admin_headers()).status_code == 200

    # The toggle endpoint stays reachable (returns 403 for non-admin, not 503).
    assert client.get("/admin/system/maintenance", headers=analyst_headers()).status_code == 403

    # /healthz is never gated.
    assert client.get("/healthz").status_code == 200

    # Turn maintenance off; non-admin callers go back to 403.
    client.put(
        "/admin/system/maintenance",
        json={"enabled": False, "message": "", "estimated_duration_minutes": 0},
        headers=admin_headers(),
    )
    assert client.get("/admin/users", headers=analyst_headers()).status_code == 403


def test_llm_providers_reports_configured_model_per_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FULL_REVIEW_1 D2: the endpoint reports the *configured* model per category.

    Not a hardcoded "deepseek" fiction. The critical_flag category must report
    a different model/base URL than fast_extract when FANY_PRD_LLM_ROUTING=1
    (the PRD mandate that the highest-stakes flags use GLM).
    """
    from fany_config import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    monkeypatch.setenv("LLM_HEALTH_PROBE_ENABLED", "false")
    monkeypatch.setenv("FANY_PRD_LLM_ROUTING", "1")
    monkeypatch.setenv("LLM_FAST_EXTRACT_OPENAI_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("LLM_FAST_EXTRACT_OPENAI_MODEL", "deepseek-chat")
    monkeypatch.setenv("LLM_JUDGMENT_OPENAI_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("LLM_JUDGMENT_OPENAI_MODEL", "deepseek-chat")
    monkeypatch.setenv("LLM_CRITICAL_FLAG_OPENAI_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
    monkeypatch.setenv("LLM_CRITICAL_FLAG_OPENAI_MODEL", "glm-4-plus")
    settings_mod.get_settings.cache_clear()

    client = _system_client()
    resp = client.get("/admin/system/llm-providers", headers=admin_headers())
    assert resp.status_code == 200
    providers = {p["category"]: p for p in resp.json()["providers"]}
    # Configured models, not a hardcoded "deepseek".
    assert providers["fast_extract"]["name"] == "deepseek-chat"
    assert providers["judgment"]["name"] == "deepseek-chat"
    assert providers["critical_flag"]["name"] == "glm-4-plus"
    # PRD routing: critical_flag differs from fast_extract on both axes.
    assert providers["critical_flag"]["base_url"] != providers["fast_extract"]["base_url"]
    assert providers["critical_flag"]["name"] != providers["fast_extract"]["name"]
    assert providers["critical_flag"]["prd_routing"] is True


def test_llm_providers_live_probe_reports_unhealthy_for_bad_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FULL_REVIEW_1 D2: with LLM_HEALTH_PROBE_ENABLED=true, a bad endpoint is unhealthy."""
    from fany_config import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    monkeypatch.setenv("LLM_HEALTH_PROBE_ENABLED", "true")
    monkeypatch.setenv("FANY_PRD_LLM_ROUTING", "1")
    # Point at a non-existent host so the probe fails fast.
    monkeypatch.setenv("LLM_FAST_EXTRACT_OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("LLM_FAST_EXTRACT_OPENAI_MODEL", "deepseek-chat")
    monkeypatch.setenv("LLM_JUDGMENT_OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("LLM_JUDGMENT_OPENAI_MODEL", "deepseek-chat")
    monkeypatch.setenv("LLM_CRITICAL_FLAG_OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("LLM_CRITICAL_FLAG_OPENAI_MODEL", "glm-4-plus")
    settings_mod.get_settings.cache_clear()

    client = _system_client()
    resp = client.get("/admin/system/llm-providers", headers=admin_headers())
    assert resp.status_code == 200
    for p in resp.json()["providers"]:
        assert p["status"] == "unhealthy"
