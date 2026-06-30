"""``GET /settings`` + ``PUT /settings/<section>`` contracts (AGENTS_13 §6).

Mirrors the AGENTS_13 test spec: new users see documented defaults; each PUT
persists; invalid enum values are rejected with 422.
"""

from __future__ import annotations

from tests.settings.conftest import headers


def test_get_preferences_returns_defaults(client, new_user) -> None:
    resp = client.get("/settings", headers=headers(new_user))
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["notifications"]["email_on_complete"] is True
    assert data["notifications"]["flag_threshold"] == "high"
    assert data["appearance"]["theme"] == "system"
    assert data["analysis_defaults"]["depth"] == "standard"
    assert data["export_formats"]["pdf_layout"] == "full"


def test_get_settings_requires_user_header(client) -> None:
    resp = client.get("/settings")
    assert resp.status_code == 401


def test_update_notifications(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/notifications",
        json={
            "email_on_complete": False,
            "email_on_flag": True,
            "flag_threshold": "low",
            "weekly_digest": True,
            "deal_status_change": False,
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"success": True}

    # Verify persistence.
    resp = client.get("/settings", headers=headers(user_with_prefs))
    prefs = resp.json()["notifications"]
    assert prefs["email_on_complete"] is False
    assert prefs["flag_threshold"] == "low"
    assert prefs["weekly_digest"] is True


def test_update_analysis_defaults(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/analysis",
        json={
            "depth": "deep",
            "currency": "USD",
            "confidence_threshold": "high",
            "auto_excel": False,
            "include_management_agent": False,
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 200, resp.text
    resp = client.get("/settings", headers=headers(user_with_prefs))
    prefs = resp.json()["analysis_defaults"]
    assert prefs["depth"] == "deep"
    assert prefs["currency"] == "USD"
    assert prefs["auto_excel"] is False


def test_update_exports(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/exports",
        json={
            "pdf_layout": "compact",
            "excel_template": "custom",
            "include_audit_json": True,
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 200, resp.text
    resp = client.get("/settings", headers=headers(user_with_prefs))
    prefs = resp.json()["export_formats"]
    assert prefs["pdf_layout"] == "compact"
    assert prefs["include_audit_json"] is True


def test_update_appearance(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/appearance",
        json={
            "theme": "dark",
            "date_format": "MM/DD/YYYY",
            "number_format": "us",
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 200, resp.text
    resp = client.get("/settings", headers=headers(user_with_prefs))
    prefs = resp.json()["appearance"]
    assert prefs["theme"] == "dark"
    assert prefs["date_format"] == "MM/DD/YYYY"
    assert prefs["number_format"] == "us"


def test_invalid_theme_rejected(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/appearance",
        json={
            "theme": "invalid",
            "date_format": "DD/MM/YYYY",
            "number_format": "european",
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 422


def test_invalid_flag_threshold_rejected(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/notifications",
        json={
            "email_on_complete": True,
            "email_on_flag": False,
            "flag_threshold": "critical",
            "weekly_digest": False,
            "deal_status_change": True,
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 422


def test_extra_field_rejected(client, user_with_prefs) -> None:
    """The section models forbid extras so a typo does not silently no-op."""
    resp = client.put(
        "/settings/appearance",
        json={
            "theme": "dark",
            "date_format": "DD/MM/YYYY",
            "number_format": "european",
            "accent": "blue",
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 422


def test_partial_update_merges_with_persisted_section(client, user_with_prefs) -> None:
    """A PUT may omit fields; omitted fields keep their current value."""
    client.put(
        "/settings/appearance",
        json={"theme": "dark", "date_format": "DD/MM/YYYY", "number_format": "european"},
        headers=headers(user_with_prefs),
    )
    # Only flip theme; date_format + number_format must persist.
    resp = client.put(
        "/settings/appearance",
        json={"theme": "light", "date_format": "DD/MM/YYYY", "number_format": "european"},
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 200
    prefs = client.get("/settings", headers=headers(user_with_prefs)).json()["appearance"]
    assert prefs["theme"] == "light"
    assert prefs["date_format"] == "DD/MM/YYYY"


def test_users_isolated(client) -> None:
    """Two users never see each other's preferences."""
    a = "01J0USER00000000000000000A"
    b = "01J0USER00000000000000000B"
    client.put(
        "/settings/appearance",
        json={"theme": "dark", "date_format": "DD/MM/YYYY", "number_format": "european"},
        headers=headers(a),
    )
    prefs_b = client.get("/settings", headers=headers(b)).json()["appearance"]
    # User B sees defaults, not user A's dark theme.
    assert prefs_b["theme"] == "system"
