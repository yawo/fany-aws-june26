"""RBAC seam: 401 without headers, 403 for non-admin (AGENTS_14 §3 + §8)."""

from __future__ import annotations

from tests.admin.conftest import admin_headers, analyst_headers

# A representative endpoint from each admin resource group — all must 403 for a
# non-admin principal and 401 without any principal headers.
ENDPOINTS = [
    ("/admin/users", "GET", None),
    ("/admin/organizations", "GET", None),
    ("/admin/licenses/tiers", "GET", None),
    ("/admin/features", "GET", None),
    ("/admin/audit-logs", "GET", None),
    ("/admin/system/status", "GET", None),
    ("/admin/system/maintenance", "GET", None),
]


def test_non_admin_receives_403_on_all_endpoints(client) -> None:
    for path, method, body in ENDPOINTS:
        resp = client.request(method, path, json=body, headers=analyst_headers())
        assert resp.status_code == 403, f"{method} {path} returned {resp.status_code}"


def test_missing_principal_returns_401(client) -> None:
    for path, method, body in ENDPOINTS:
        resp = client.request(method, path, json=body)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}"


def test_admin_can_access_all_endpoints(client) -> None:
    for path, method, body in ENDPOINTS:
        resp = client.request(method, path, json=body, headers=admin_headers())
        assert (
            resp.status_code == 200
        ), f"{method} {path} returned {resp.status_code}: {resp.text[:200]}"


def test_admin_role_required_message_mentions_admin(client) -> None:
    resp = client.get("/admin/users", headers=analyst_headers())
    assert resp.status_code == 403
    assert "admin" in resp.json()["detail"].lower()
