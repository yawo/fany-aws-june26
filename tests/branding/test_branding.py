"""Branding configuration + logo tests (AGENTS_19 §5)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.branding.conftest import (
    admin_headers,
    analyst_headers,
)


def test_healthz(client: TestClient) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["service"] == "branding"


def test_get_branding_returns_defaults(client: TestClient) -> None:
    resp = client.get("/settings/branding", headers=admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["primary_color"] == "#0F172A"
    assert body["font_family"] == "Inter"
    assert body["email_from_name"] == "Fany"


def test_get_branding_requires_principal(client: TestClient) -> None:
    resp = client.get("/settings/branding")
    assert resp.status_code == 401


def test_update_brand_colors(client: TestClient) -> None:
    resp = client.put(
        "/settings/branding",
        json={
            "primary_color": "#FF0000",
            "secondary_color": "#00FF00",
            "accent_color": "#0000FF",
            "font_family": "Roboto",
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    brand = client.get("/settings/branding", headers=admin_headers()).json()
    assert brand["primary_color"] == "#FF0000"
    assert brand["secondary_color"] == "#00FF00"
    assert brand["accent_color"] == "#0000FF"
    assert brand["font_family"] == "Roboto"


def test_update_brand_email_from_name(client: TestClient) -> None:
    resp = client.put(
        "/settings/branding",
        json={
            "primary_color": "#0F172A",
            "secondary_color": "#3B82F6",
            "accent_color": "#10B981",
            "font_family": "Inter",
            "email_from_name": "Acme Capital",
            "email_reply_to": "deals@acme.capital",
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 200
    brand = client.get("/settings/branding", headers=admin_headers()).json()
    assert brand["email_from_name"] == "Acme Capital"
    assert brand["email_reply_to"] == "deals@acme.capital"


def test_update_brand_invalid_color_rejected(client: TestClient) -> None:
    resp = client.put(
        "/settings/branding",
        json={
            "primary_color": "red",
            "secondary_color": "#00FF00",
            "accent_color": "#0000FF",
            "font_family": "Inter",
        },
        headers=admin_headers(),
    )
    assert resp.status_code == 422


def test_analyst_can_read_branding(client: TestClient) -> None:
    # Branding is a settings surface; analysts can read their org's brand.
    resp = client.get("/settings/branding", headers=analyst_headers())
    assert resp.status_code == 200


def test_branding_isolated_per_org(client: TestClient) -> None:
    client.put(
        "/settings/branding",
        json={
            "primary_color": "#FF0000",
            "secondary_color": "#00FF00",
            "accent_color": "#0000FF",
            "font_family": "Inter",
        },
        headers=admin_headers(),
    )
    # A different org sees the defaults (no cross-org leak).
    other = client.get(
        "/settings/branding",
        headers={
            "X-User-Id": "01HK153X000000000000000011",
            "X-User-Role": "admin",
            "X-User-Org": "01HK153X000000000000000099",
        },
    )
    assert other.status_code == 200
    assert other.json()["primary_color"] == "#0F172A"


def _png_bytes() -> bytes:
    # 1x1 PNG (transparent).
    return bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
        "890000000a49444154789c63000100000005000100d2db1d3c0000000049454e"
        "44ae426082"
    )


def test_upload_logo_stores_and_serves(client: TestClient) -> None:
    data = _png_bytes()
    resp = client.post(
        "/settings/branding/logo",
        files={"file": ("logo.png", data, "image/png")},
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "logo_url" in body
    assert body["size_bytes"] == len(data)
    # The brand config reflects the uploaded logo.
    brand = client.get("/settings/branding", headers=admin_headers()).json()
    assert brand["logo_url"] == body["logo_url"]
    # The logo is served back over the asset route.
    served = client.get(body["logo_url"])
    assert served.status_code == 200
    assert served.content == data


def test_upload_logo_unsupported_type_rejected(client: TestClient) -> None:
    resp = client.post(
        "/settings/branding/logo",
        files={"file": ("logo.txt", b"hello", "text/plain")},
        headers=admin_headers(),
    )
    assert resp.status_code == 415


def test_upload_logo_too_large_rejected(client: TestClient) -> None:
    # 6 MB > 5 MB default.
    big = b"\x00" * (6 * 1024 * 1024)
    resp = client.post(
        "/settings/branding/logo",
        files={"file": ("logo.png", big, "image/png")},
        headers=admin_headers(),
    )
    assert resp.status_code == 413


def test_delete_logo(client: TestClient) -> None:
    data = _png_bytes()
    client.post(
        "/settings/branding/logo",
        files={"file": ("logo.png", data, "image/png")},
        headers=admin_headers(),
    )
    resp = client.delete("/settings/branding/logo", headers=admin_headers())
    assert resp.status_code == 200
    brand = client.get("/settings/branding", headers=admin_headers()).json()
    assert brand["logo_url"] is None


def test_upload_logo_dark(client: TestClient) -> None:
    data = _png_bytes()
    resp = client.post(
        "/settings/branding/logo-dark",
        files={"file": ("logo-dark.png", data, "image/png")},
        headers=admin_headers(),
    )
    assert resp.status_code == 200, resp.text
    brand = client.get("/settings/branding", headers=admin_headers()).json()
    assert brand["logo_url_dark"] is not None
