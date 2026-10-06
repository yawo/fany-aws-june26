"""401 without token; 403 cross-deal (AGENTS_10 success criterion)."""

from __future__ import annotations

from tests.portal.conftest import DEAL, auth_headers, token_for


def test_unauthenticated_bff_returns_401(bff) -> None:
    for path in (
        "/bff/auth/whoami",
        "/bff/documents?deal_id=" + DEAL,
        "/bff/graph?deal_id=" + DEAL,
        "/bff/audit/events",
    ):
        resp = bff.get(path)
        assert resp.status_code == 401, f"{path}: {resp.status_code} {resp.text}"


def test_invalid_scheme_returns_401(bff) -> None:
    resp = bff.get("/bff/auth/whoami", headers={"Authorization": "Basic abc"})
    assert resp.status_code == 401


def test_cross_deal_access_returns_403(bff) -> None:
    # Principal scoped to DEAL only; another deal must 403.
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.get(
        "/bff/documents",
        params={"deal_id": "01J0OTHER00000000000000000"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_scoped_principal_can_access_own_deal(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.get("/bff/documents", params={"deal_id": DEAL}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["documents"]


def test_whoami_returns_principal(bff) -> None:
    token = token_for(bff, user_id="a", client_id="c", deal_ids=["d1"])
    resp = bff.get("/bff/auth/whoami", headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"] == "a"
    assert body["client_id"] == "c"
    assert body["deal_ids"] == ["d1"]


def test_unauthenticated_upload_returns_401(bff) -> None:
    resp = bff.post(
        "/bff/documents",
        files={"file": ("annual.pdf", b"%PDF", "application/pdf")},
        headers={"X-Deal-Id": DEAL},
    )
    assert resp.status_code == 401


def test_cross_deal_post_returns_403(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.post(
        "/bff/agents/run",
        params={"deal_id": "01J0OTHER00000000000000000"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_cross_deal_feedback_returns_403(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.post(
        "/bff/feedback",
        json={
            "target_ulid": "01J0ADJ",
            "decision": "rejected",
            "rejection_reason": "judgment_disagreement",
            "reason": "wrong",
            "analyst_id": "a",
            "deal_id": "01J0OTHER00000000000000000",
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 403
