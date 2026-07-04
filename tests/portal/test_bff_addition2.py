"""BFF routes for PLAN_ADDITION_2 features (AGENTS_20/21/22).

Verifies the portal exposes evidence drill-down, page render, deal Q&A, and the
flag lifecycle board — deal-scoped so a principal can only reach their deals.
"""

from __future__ import annotations

from tests.portal.conftest import DEAL, DOC_ULID, auth_headers, token_for


def _tok(bff):
    return token_for(bff, deal_ids=[DEAL])


def test_evidence_drilldown(bff) -> None:
    tok = _tok(bff)
    r = bff.get(
        f"/bff/evidence/01J0ADJ00000000000000AD01",
        params={"deal_id": DEAL},
        headers=auth_headers(tok),
    )
    assert r.status_code == 200
    body = r.json()
    assert body["rule_id"] == "cfi.lease.capitalisation"
    assert body["source_refs"][0]["page"] == 47


def test_evidence_page_png(bff) -> None:
    tok = _tok(bff)
    r = bff.get(
        f"/bff/evidence/document/{DOC_ULID}/page/47",
        params={"deal_id": DEAL, "adjustment_id": "01J0ADJ00000000000000AD01"},
        headers=auth_headers(tok),
    )
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content[:4] == b"\x89PNG"


def test_evidence_is_deal_scoped(bff) -> None:
    # A principal with no access to DEAL is bounced (cross-tenant isolation).
    tok = token_for(bff, deal_ids=["01J0OTHERDEAL00000000000001"])
    r = bff.get(
        "/bff/evidence/01J0ADJ00000000000000AD01",
        params={"deal_id": DEAL},
        headers=auth_headers(tok),
    )
    assert r.status_code in (401, 403)


def test_deal_qa(bff) -> None:
    tok = _tok(bff)
    r = bff.post(
        f"/bff/deals/{DEAL}/qa",
        json={"question": "third-party acquiring exposure?"},
        headers=auth_headers(tok),
    )
    assert r.status_code == 200
    assert r.json()["found"] is True
    assert r.json()["citations"][0]["page"] == 47


def test_flag_board_and_status(bff) -> None:
    tok = _tok(bff)
    board = bff.get(f"/bff/deals/{DEAL}/flag-board", headers=auth_headers(tok))
    assert board.status_code == 200
    assert board.json()["flags"][0]["status"] == "open"

    upd = bff.put(
        f"/bff/deals/{DEAL}/flags/01J0FLG00000000000000FL01/status",
        json={"status": "assigned", "assignee": "assoc@fund"},
        headers=auth_headers(tok),
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "assigned"
