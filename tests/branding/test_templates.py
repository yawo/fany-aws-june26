"""Email template rendering tests (AGENTS_19 §5)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.branding.conftest import admin_headers


def test_list_email_templates_returns_defaults(client: TestClient) -> None:
    resp = client.get("/settings/email-templates", headers=admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    types = {t["type"] for t in body["templates"]}
    assert types == {"analysis_complete", "invite", "alert", "password_reset"}
    for t in body["templates"]:
        assert t["has_custom"] is False
        assert t["last_updated"] is None


def test_get_email_template_returns_default_subject(client: TestClient) -> None:
    resp = client.get("/settings/email-templates/analysis_complete", headers=admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["type"] == "analysis_complete"
    assert "{{ company_name }}" in body["subject_template"]
    assert "company_name" in body["variables"]


def test_get_email_template_unknown_type_returns_404(client: TestClient) -> None:
    resp = client.get("/settings/email-templates/unknown_type", headers=admin_headers())
    assert resp.status_code == 404


def test_custom_email_template(client: TestClient) -> None:
    resp = client.put(
        "/settings/email-templates/analysis_complete",
        json={
            "subject_template": "Your analysis for {{ company_name }} is ready",
            "body_template": "<h1>Analysis Complete</h1><p>Signal: {{ signal }}</p>",
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    # The override is reflected on get + list.
    body = client.get("/settings/email-templates/analysis_complete", headers=admin_headers()).json()
    assert body["subject_template"] == "Your analysis for {{ company_name }} is ready"
    listed = client.get("/settings/email-templates", headers=admin_headers()).json()
    item = next(t for t in listed["templates"] if t["type"] == "analysis_complete")
    assert item["has_custom"] is True
    assert item["last_updated"] is not None


def test_template_preview(client: TestClient) -> None:
    resp = client.post(
        "/settings/email-templates/analysis_complete/preview",
        json={
            "subject_template": "Analysis: {{ company_name }}",
            "body_template": "<p>{{ signal }}</p>",
            "sample_data": {
                "company_name": "Test Corp",
                "signal": "Proceed",
            },
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["subject"] == "Analysis: Test Corp"
    assert "Proceed" in body["body_html"]


def test_invalid_template_variable_saved_not_validated(client: TestClient) -> None:
    # Variables are not validated at save time (AGENTS_19 §5).
    resp = client.put(
        "/settings/email-templates/analysis_complete",
        json={
            "subject_template": "{{ undefined_var }}",
            "body_template": "<p>Test</p>",
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200


def test_preview_undefined_variable_renders_empty(client: TestClient) -> None:
    # Preview is forgiving (undefined renders empty) so a half-written template
    # still previews.
    resp = client.post(
        "/settings/email-templates/analysis_complete/preview",
        json={
            "subject_template": "Hello {{ missing }}",
            "body_template": "<p>{{ also_missing }}</p>",
            "sample_data": {},
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "Hello" in body["subject"]


def test_delete_email_template_reverts_to_default(client: TestClient) -> None:
    client.put(
        "/settings/email-templates/invite",
        json={
            "subject_template": "Custom invite",
            "body_template": "<p>Custom body</p>",
        },
        headers=admin_headers(),
    )
    resp = client.delete("/settings/email-templates/invite", headers=admin_headers())
    assert resp.status_code == 200
    body = client.get("/settings/email-templates/invite", headers=admin_headers()).json()
    assert body["subject_template"] == "You've been invited to {{ organization_name }}"


def test_template_variables_merge_subject_and_body(client: TestClient) -> None:
    body = client.get("/settings/email-templates/alert", headers=admin_headers()).json()
    # The default alert template references alert_title in subject + body, and
    # alert_message / alert_url in the body.
    assert "alert_title" in body["variables"]
    assert "alert_message" in body["variables"]


def test_template_isolated_per_org(client: TestClient) -> None:
    client.put(
        "/settings/email-templates/invite",
        json={
            "subject_template": "Org A invite",
            "body_template": "<p>Org A</p>",
        },
        headers=admin_headers(),
    )
    other = client.get(
        "/settings/email-templates/invite",
        headers={
            "X-User-Id": "01HK153X000000000000000011",
            "X-User-Role": "admin",
            "X-User-Org": "01HK153X000000000000000099",
        },
    )
    assert other.status_code == 200
    # Other org sees the default, not Org A's custom template.
    assert other.json()["subject_template"] == ("You've been invited to {{ organization_name }}")
