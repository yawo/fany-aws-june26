"""Portal BFF GET /bff/rules/changelog (AGENTS_29.3).

Client-facing transparency: the BFF forwards the org's own deal_ids so the
fund's own contribution ("4 from your fund") is attributed, without exposing
the rules service to the browser.
"""

from __future__ import annotations

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import RulesClient
from fastapi.testclient import TestClient

from tests.portal.conftest import auth_headers, token_for


def _rules_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/rules/changelog":
        # Echo how many deal_ids the BFF forwarded as "your" contribution.
        deal_ids = request.url.params.get("deal_ids", "")
        yours = len([d for d in deal_ids.split(",") if d])
        return httpx.Response(
            200,
            json={
                "release_version": "1.4",
                "total_validations": 23,
                "your_validations": yours,
                "engine_updates": 5,
                "entries": [],
            },
        )
    return httpx.Response(404, json={"error": "unmocked"})


def _bff() -> TestClient:
    app = create_app(
        settings=PortalSettings(),
        rules_client=RulesClient("http://rules", transport=httpx.MockTransport(_rules_handler)),
    )
    return TestClient(app)


@pytest.fixture
def bff() -> TestClient:
    return _bff()


def test_changelog_requires_auth(bff: TestClient) -> None:
    assert bff.get("/bff/rules/changelog").status_code == 401


def test_changelog_attributes_own_fund_from_principal_deals(bff: TestClient) -> None:
    token = token_for(bff, deal_ids=["d1", "d2"])
    resp = bff.get("/bff/rules/changelog", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["release_version"] == "1.4"
    assert body["total_validations"] == 23
    # The BFF forwarded the principal's two deals -> both attributed to the fund.
    assert body["your_validations"] == 2
