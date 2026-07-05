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
        "/bff/evidence/01J0ADJ00000000000000AD01",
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


def test_ebitda_bridge_click_through(bff) -> None:
    tok = _tok(bff)
    r = bff.get(f"/bff/output/{DEAL}/ebitda-bridge", headers=auth_headers(tok))
    assert r.status_code == 200
    steps = r.json()["steps"]
    clickable = [s for s in steps if s["adjustment_id"] is not None]
    assert clickable and clickable[0]["adjustment_id"] == "01J0ADJ00000000000000AD01"


def test_ebitda_bridge_is_deal_scoped(bff) -> None:
    tok = token_for(bff, deal_ids=["01J0OTHERDEAL00000000000001"])
    r = bff.get(f"/bff/output/{DEAL}/ebitda-bridge", headers=auth_headers(tok))
    assert r.status_code in (401, 403)


def test_run_progress_stage_tracker(bff) -> None:
    from tests.portal.conftest import RUN_ID

    tok = _tok(bff)
    r = bff.get(f"/bff/deals/{DEAL}/runs/{RUN_ID}/progress", headers=auth_headers(tok))
    assert r.status_code == 200
    body = r.json()
    assert body["stages_total"] == 6 and body["stages_done"] == 1
    assert body["current_stage"] == "ingested"


def test_run_progress_is_deal_scoped(bff) -> None:
    from tests.portal.conftest import RUN_ID

    tok = token_for(bff, deal_ids=["01J0OTHERDEAL00000000000001"])
    r = bff.get(f"/bff/deals/{DEAL}/runs/{RUN_ID}/progress", headers=auth_headers(tok))
    assert r.status_code in (401, 403)


def test_meeting_pack_returns_pdf(bff) -> None:
    tok = _tok(bff)
    r = bff.post(f"/bff/deals/{DEAL}/meeting-pack", headers=auth_headers(tok))
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"


def test_share_create_list_revoke_and_access_log(bff) -> None:
    tok = _tok(bff)
    created = bff.post(
        f"/bff/deals/{DEAL}/shares",
        json={"artifact": "one_page", "recipient_email": "lender@bank.com"},
        headers=auth_headers(tok),
    )
    assert created.status_code == 201
    share_id = created.json()["id"]

    listed = bff.get(f"/bff/deals/{DEAL}/shares", headers=auth_headers(tok)).json()
    assert listed["shares"][0]["access_count"] == 14  # "opened 14 times"
    assert "token" not in listed["shares"][0]  # never leak the token

    revoked = bff.delete(f"/bff/deals/{DEAL}/shares/{share_id}", headers=auth_headers(tok))
    assert revoked.status_code == 204


def test_shares_are_deal_scoped(bff) -> None:
    tok = token_for(bff, deal_ids=["01J0OTHERDEAL00000000000001"])
    r = bff.get(f"/bff/deals/{DEAL}/shares", headers=auth_headers(tok))
    assert r.status_code in (401, 403)


def test_open_flags_across_my_deals(bff) -> None:
    tok = _tok(bff)
    r = bff.get("/bff/flags/open", headers=auth_headers(tok))
    assert r.status_code == 200
    body = r.json()
    assert body["total_open"] >= 1
    assert body["deals"][0]["deal_id"] == DEAL
    assert body["deals"][0]["open_count"] >= 1


def test_open_flags_only_covers_my_deals(bff) -> None:
    # A principal scoped to a different deal sees none of DEAL's flags.
    tok = token_for(bff, deal_ids=["01J0OTHERDEAL00000000000001"])
    body = bff.get("/bff/flags/open", headers=auth_headers(tok)).json()
    assert all(d["deal_id"] != DEAL for d in body["deals"])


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
