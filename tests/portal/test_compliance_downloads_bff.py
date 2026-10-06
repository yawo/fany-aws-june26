"""Portal BFF: compliance + request-list + portfolio-snapshot downloads.

Covers the frontend-wiring leftovers for AGENTS_27/30/31:
- the disclosure annex body is assembled from the deal's own audit trail;
- request list, vendor pack, delta memo, offboard all proxy the right upstream;
- portfolio snapshot/memo routes stay inside the principal's fund.
"""

from __future__ import annotations

from tests.portal.conftest import ADMIN_USER, DEAL, auth_headers, token_for


def test_downloads_require_auth(bff) -> None:
    assert bff.get(f"/bff/documents/{DEAL}/request-list").status_code == 401
    assert bff.post(f"/bff/deals/{DEAL}/disclosure-annex").status_code == 401
    assert bff.get("/bff/compliance/vendor-security-pack.pdf").status_code == 401
    assert bff.post(f"/bff/deals/{DEAL}/offboard").status_code == 401
    assert bff.post("/bff/portfolio/companies/c1/snapshot", json={}).status_code == 401


def test_request_list_download(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.get(f"/bff/documents/{DEAL}/request-list", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert "annual_report" in resp.json()["text"]


def test_request_list_pdf_download(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.get(f"/bff/documents/{DEAL}/request-list.pdf", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.content[:4] == b"%PDF"
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["content-disposition"].endswith('request_list.pdf"')


def test_disclosure_annex_body_assembled_from_audit_trail(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.post(f"/bff/deals/{DEAL}/disclosure-annex", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.content[:4] == b"%PDF"
    assert resp.headers["content-type"] == "application/pdf"


def test_annex_body_helper_pulls_real_versions_from_trail() -> None:
    from fany_portal.api.app import _annex_body_from_trail

    export = {
        "events": [
            {"rules_version": "cfi-1.4.0", "extractor_version": "x-2", "agent_version": "a-3"},
            {"rules_version": "cfi.expense-1.2.1"},
            {"extra": {"model": "gpt-judge-1", "llm_category": "judgment"}},
        ]
    }
    body = _annex_body_from_trail(export)
    assert body["rule_versions"] == ["cfi-1.4.0", "cfi.expense-1.2.1"]
    # Per-call model strings win when the trail carries them.
    assert body["models_by_category"] == {"judgment": "gpt-judge-1"}


def test_annex_body_reads_models_by_category_dict() -> None:
    from fany_portal.api.app import _annex_body_from_trail

    # AGENTS_30: the harness records the run's real models as a dict in extra.
    export = {
        "events": [
            {"rules_version": "cfi-1.4.0", "extractor_version": "x-2", "agent_version": "a-3"},
            {"extra": {"models_by_category": {"judgment": "gpt-judge-1", "fast_extract": "gpt-fast-2"}}},
        ]
    }
    body = _annex_body_from_trail(export)
    assert body["models_by_category"] == {"judgment": "gpt-judge-1", "fast_extract": "gpt-fast-2"}


def test_annex_body_falls_back_to_component_versions() -> None:
    from fany_portal.api.app import _annex_body_from_trail

    body = _annex_body_from_trail(
        {"events": [{"rules_version": "r-1", "extractor_version": "x-2", "agent_version": "a-3"}]}
    )
    assert body["models_by_category"] == {"extraction": "x-2", "analysis": "a-3"}


def test_vendor_security_pack_download(bff) -> None:
    token = token_for(bff)
    resp = bff.get("/bff/compliance/vendor-security-pack.pdf", headers=auth_headers(token))
    assert resp.status_code == 200
    assert resp.content[:4] == b"%PDF"


def test_offboard_deal_requires_admin(bff) -> None:
    # Destructive purge: an analyst on the deal must not be able to trigger it.
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.post(f"/bff/deals/{DEAL}/offboard", headers=auth_headers(token))
    assert resp.status_code == 403


def test_offboard_deal(bff) -> None:
    token = token_for(bff, user_id=ADMIN_USER, deal_ids=[DEAL])
    resp = bff.post(f"/bff/deals/{DEAL}/offboard", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["documents_purged"] == 3


def test_snapshot_upload_scoped_to_fund(bff) -> None:
    token = token_for(bff, client_id="client-7")
    # c1 belongs to the fund (conftest grid); the write is accepted.
    ok = bff.post(
        "/bff/portfolio/companies/c1/snapshot",
        json={"period": "2026-Q2", "ebitda": 1.0},
        headers=auth_headers(token),
    )
    assert ok.status_code == 201, ok.text
    # A company_id not in the fund's grid is rejected (cross-fund guard).
    denied = bff.post(
        "/bff/portfolio/companies/other-fund-co/snapshot",
        json={"period": "2026-Q2", "ebitda": 1.0},
        headers=auth_headers(token),
    )
    assert denied.status_code == 404
    # The browser can no longer hand the BFF an AdjustedFinancials payload.
    spoof = bff.post(
        "/bff/portfolio/companies/c1/snapshot",
        json={"period": "2026-Q3", "adjusted_financials": {"status": "completed"}},
        headers=auth_headers(token),
    )
    assert spoof.status_code == 422


def test_delta_memo_download(bff) -> None:
    token = token_for(bff, client_id="client-7")
    resp = bff.get("/bff/portfolio/companies/c1/delta-memo.pdf", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.content[:4] == b"%PDF"


def test_engine_snapshot_is_built_from_the_run_server_side(bff) -> None:
    """REVIEW_OPUS_OCT H1: the quarter's engine run is the snapshot, read by the BFF."""
    from tests.portal.conftest import DEAL

    token = token_for(bff, client_id="client-7", deal_ids=[DEAL])
    ok = bff.post(
        "/bff/portfolio/companies/c1/snapshot",
        json={"period": "2026-Q2", "run_id": "RUN"},
        headers=auth_headers(token),
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["deal_id"] == DEAL  # taken from the run, not the browser
    assert body["adjusted_financials"] == {"adjustments": []}
    # A run on a deal outside the principal's allow-list is refused.
    other = token_for(bff, client_id="client-7", deal_ids=["01J0SOMEOTHERDEAL000000001"])
    denied = bff.post(
        "/bff/portfolio/companies/c1/snapshot",
        json={"period": "2026-Q2", "run_id": "RUN"},
        headers=auth_headers(other),
    )
    assert denied.status_code == 403


def test_manual_snapshot_is_marked_unverified(bff) -> None:
    token = token_for(bff, client_id="client-7")
    resp = bff.post(
        "/bff/portfolio/companies/c1/snapshot",
        json={"period": "2026-Q2", "ebitda": 5.0},
        headers=auth_headers(token),
    )
    assert resp.json()["adjusted_financials"]["status"] == "unverified"
