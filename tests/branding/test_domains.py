"""Custom domain verification + TLS tests (AGENTS_19 §5)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.branding.conftest import (
    MockDnsResolver,
    admin_headers,
)


def test_add_domain_creates_dns_instructions(client: TestClient) -> None:
    resp = client.post(
        "/settings/domains",
        json={"domain": "deals.mycompany.com"},
        headers=admin_headers(),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["id"]
    assert body["domain"] == "deals.mycompany.com"
    assert body["verification_token"]
    assert body["dns_instructions"]["type"] == "TXT"
    assert body["dns_instructions"]["name"] == "_fany-verify"
    assert body["dns_instructions"]["value"] == body["verification_token"]
    assert body["cname_target"].endswith("custom.fany.ai")
    # Visible on list.
    listed = client.get("/settings/domains", headers=admin_headers()).json()
    assert listed["domains"][0]["domain"] == "deals.mycompany.com"
    assert listed["domains"][0]["status"] == "pending"
    assert listed["domains"][0]["dns_instructions"]["type"] == "CNAME"


def test_add_duplicate_domain_rejected(client: TestClient) -> None:
    client.post(
        "/settings/domains",
        json={"domain": "deals.mycompany.com"},
        headers=admin_headers(),
    )
    resp = client.post(
        "/settings/domains",
        json={"domain": "deals.mycompany.com"},
        headers=admin_headers(),
    )
    assert resp.status_code == 409


def test_verify_domain_requires_txt_and_cname(
    client: TestClient, mock_dns: MockDnsResolver
) -> None:
    created = client.post(
        "/settings/domains",
        json={"domain": "verify.example.com"},
        headers=admin_headers(),
    ).json()
    domain_id = created["id"]
    token = created["verification_token"]
    cname_target = created["cname_target"]
    # No records published yet -> verification fails.
    resp = client.post(f"/settings/domains/{domain_id}/verify", headers=admin_headers())
    body = resp.json()
    assert body["verified"] is False
    assert body["status"] == "pending"
    # Publish both records -> verification succeeds + TLS provisions.
    mock_dns.add_txt_record("_fany-verify.verify.example.com", token)
    mock_dns.add_cname_record("verify.example.com", cname_target)
    resp = client.post(f"/settings/domains/{domain_id}/verify", headers=admin_headers())
    body = resp.json()
    assert body["verified"] is True
    assert body["status"] == "active"  # TLS provisioned automatically
    # TLS status reflects the provisioned certificate.
    tls = client.get(f"/settings/domains/{domain_id}/tls-status", headers=admin_headers()).json()
    assert tls["provisioned"] is True
    assert tls["certificate_expiry"] is not None
    assert tls["next_renewal_at"] is not None


def test_verify_domain_only_txt_is_not_enough(
    client: TestClient, mock_dns: MockDnsResolver
) -> None:
    created = client.post(
        "/settings/domains",
        json={"domain": "txt-only.example.com"},
        headers=admin_headers(),
    ).json()
    domain_id = created["id"]
    mock_dns.add_txt_record("_fany-verify.txt-only.example.com", created["verification_token"])
    # CNAME missing -> verification fails.
    resp = client.post(f"/settings/domains/{domain_id}/verify", headers=admin_headers())
    body = resp.json()
    assert body["verified"] is False
    assert body["status"] == "pending"


def test_verify_domain_unknown_id_returns_404(client: TestClient) -> None:
    resp = client.post(
        "/settings/domains/01KW9CQ854VYHV6EQ7XCCQSSNQ/verify",
        headers=admin_headers(),
    )
    assert resp.status_code == 404


def test_delete_domain(client: TestClient) -> None:
    created = client.post(
        "/settings/domains",
        json={"domain": "delete.example.com"},
        headers=admin_headers(),
    ).json()
    domain_id = created["id"]
    resp = client.delete(f"/settings/domains/{domain_id}", headers=admin_headers())
    assert resp.status_code == 200
    listed = client.get("/settings/domains", headers=admin_headers()).json()
    assert listed["domains"] == []


def test_domain_cross_org_isolation(client: TestClient) -> None:
    created = client.post(
        "/settings/domains",
        json={"domain": "isolated.example.com"},
        headers=admin_headers(),
    ).json()
    domain_id = created["id"]
    # A different org cannot see / verify / delete the domain (404, no leak).
    other = {
        "X-User-Id": "01HK153X000000000000000011",
        "X-User-Role": "admin",
        "X-User-Org": "01HK153X000000000000000099",
    }
    assert client.get(f"/settings/domains/{domain_id}/tls-status", headers=other).status_code == 404
    assert client.post(f"/settings/domains/{domain_id}/verify", headers=other).status_code == 404
    assert client.delete(f"/settings/domains/{domain_id}", headers=other).status_code == 404


def test_tls_status_before_provisioning(client: TestClient) -> None:
    created = client.post(
        "/settings/domains",
        json={"domain": "unverified.example.com"},
        headers=admin_headers(),
    ).json()
    tls = client.get(
        f"/settings/domains/{created['id']}/tls-status", headers=admin_headers()
    ).json()
    assert tls["provisioned"] is False
    assert tls["certificate_expiry"] is None
    assert tls["next_renewal_at"] is None
